# Webacy integration plan (Solana)

This document is a plan for adding Webacy Risk Score data to SolWhale Pro as a clearly labelled second source next to our independent on-chain checks. It is not a live integration, and it is not a partnership or endorsement.

**SolWhale Labs** — https://github.com/solwhalelabs/solwhale-pro

This is the Solana integration described in SolWhale Labs' application to the Webacy / DD.xyz Startup Accelerator programme (not yet decided): tests and documentation within three weeks of award, once API access is provided, with a stated completion date of 27 December 2026. That date assumes an award on 6 December 2026; if access comes later, it moves with it. The programme allows up to three months.

## Goal

Paid wallet-intelligence and token due-diligence reports already list on-chain risk flags (mint and freeze authority, holder concentration, token age, Raydium AMM v4 pool liquidity). They are a list of flags, not a safety verdict. Section 7 of the token report states what was not checked, including honeypot / sell simulation and insider / bundled / sniper clustering.

If the application is awarded and API access is provided, SolWhale Pro will call Webacy's Solana-capable endpoints with `chain=sol` and attach a clearly labelled Webacy block to those reports, filling some of those documented gaps. On-chain facts stay authoritative for mint and freeze state. Webacy data does not replace them and does not turn the report into a pass/fail rating.

This plan does not cover whale-alert digests, the checkout page, or any client-side code.

## Current state

Checked against this repository's `main` on 28 November 2026 (commit `0ae3552`). Spec pages cited below were retrieved the same day.

### What exists today

- Wallet and token reports are built from Solana RPC and on-chain Raydium AMM v4 pool reserves. Sold output is on-chain only. See `docs/DATA_LICENCES.md`.
- Reports and alert digests are emailed by the team. No automatic sending is promised. The public promise is a reply within 24 hours. See `docs/PRICING.md` and the README.
- There is **no** Webacy client in this tree (`solwhale_pro/` has no Webacy module; nothing imports a Webacy SDK or host).
- No report, sample, or public page includes Webacy data.
- No Webacy API key is present in the repository. This plan does not create one.

### What is planned (not built)

- A small server-side client for the four Solana endpoints listed below, reading the key from an environment variable.
- An explicit opt-in (default off) that can attach a Webacy section to token and wallet HTML/Markdown.
- Fixture tests against recorded response shapes, with HTTP mocked, so CI does not need a key.
- A later update to the public README and data-licence table, only after the wired feature exists and has passed QA. Until then, "on-chain data" in the README remains accurate.

Nothing below is a promise to buyers until the relevant step has passed QA.

## Architecture and data flow

Today a paid report is produced as follows:

1. `solwhale_pro.fulfil.fulfil_order` accepts a verified paid order and calls `solwhale_pro.cli.generate`.
2. `generate` calls `build_wallet_report` (`solwhale_pro/wallet.py`) or `build_token_report` (`solwhale_pro/token.py`), then `solwhale_pro.render.render`.
3. `wallet_doc` / `token_doc` turn the report dict into Markdown and HTML. The token report already has a "What was NOT checked" section and a Sources list.
4. Files are written under the order id for the operator and emailed by the team. They are not served at a public `/orders/<order_id>/` URL.

The planned plug-in points are those same functions. A future Webacy client would run **after** the on-chain build, attach a structured payload to the report dict (or record that the check was skipped), and a new render section would display it. `cli.generate` already sits on both the operator CLI and the fulfilment path, so wiring at `build_*` plus `render` covers both. The alerts poller (`solwhale_pro/alerts.py`) is out of scope.

Fulfilment must succeed if Webacy is disabled, the key is unset, the request times out, or the API returns an error. Skip the block and say it was not checked. Do not hard-fail a paid report on a third-party outage.

The API key stays on the operator machine that runs fulfilment. It must never be shipped to the public checkout site or any browser page.

```text
  order (verified payment)
        |
        v
  fulfil_order  -->  generate
                        |
        +---------------+---------------+
        |                               |
        v                               v
  build_wallet_report /          render (HTML + Markdown)
  build_token_report
        |                               ^
        |  on-chain RPC + pool reserves |
        |                               |
        +-- planned: optional Webacy ---+
            GET chain=sol, x-api-key
            from WEBACY_API_KEY
            on failure: omit block,
            do not fail the report
```

## Endpoints

### Spec sources (retrieved 28 November 2026)

OpenAPI **1.45.0**, as published on docs.webacy.com:

| Topic | URL |
|---|---|
| Base URL, response format, fail-closed guidance | https://docs.webacy.com/api-reference/introduction |
| Auth header `x-api-key` (not `Authorization`) | https://docs.webacy.com/api-reference/authentication |
| Rate limits by plan; Demo is 500 requests/month, 1 request/second, burst 2 | https://docs.webacy.com/rate-limits |
| `GET /addresses/{address}` | https://docs.webacy.com/api-reference/threat-risks/threat-considerations-for-an-address |
| `GET /trading-lite/{address}` | https://docs.webacy.com/api-reference/trading-lite/get-simplified-token-analysis-with-security-indicators |
| `GET /holder-analysis/{address}` | https://docs.webacy.com/api-reference/holder-analysis/get-detailed-early-holder-analysis-for-a-token |
| `GET /quick-profile/{walletAddress}` | https://docs.webacy.com/api-reference/exposure-risk/understand-the-risk-profile-risk-exposure-of-an-address |
| `/contracts/{contractAddress}` (not used; no Solana) | https://docs.webacy.com/api-reference/contract-risk/get-a-real-time-analysis-for-a-given-contract-address |
| Chain matrix (agent reference) | https://docs.webacy.com/integrations/agent-reference |

Production base URL: `https://api.webacy.com`. Development: `https://api-development.webacy.com`. There is no `/api/` path prefix; a request to `https://api.webacy.com/api/...` is rejected. v2 endpoints have no version prefix.

The agent reference states that `chain` defaults to `eth` if it is omitted. Every call in this integration must send `chain=sol` explicitly.

### Endpoint map (`chain=sol` on every call)

| Method | Path | Used for | What it can add to a report |
|---|---|---|---|
| GET | `/addresses/{address}` | Token mint or wallet | Threat considerations: `overallRisk`, `analyzed`, `issues`, and freshness via `data_as_of` (`analyzed_at` is documented as deprecated). A score of 0 is not automatically "clean": the docs require checking `analyzed`. Useful as a third-party risk panel on both report types. This endpoint may return HTTP 202 (`AnalysisPending`) for a cold analysis. |
| GET | `/trading-lite/{address}` | Token mint | On Solana, the full `TradingLiteAnalysis`: mintable / freezable (cross-check of our on-chain mint facts), bundler and sniper percentages, top-10 holder share, developer holding, Token-2022 transfer fee and primary Raydium pool fees, `lastAnalyzedSlot`. This is the main fill for gaps listed in token-report section 7 (bundled / sniper clustering). It is still not a complete wash-trading study. First call is documented at about 2–5 seconds on Solana; cache TTL is 5 minutes (1 minute when degraded). |
| GET | `/holder-analysis/{address}` | Token mint | Early-holder behaviour in the first ~10 hours after mint. Retention: Solana tokens launched in the last 12 months. Older tokens may return HTTP 200 with `data_availability: unsupported_token_age` (do not treat that as "zero holders"). `provider_unavailable` is transient and may be retried. A mature mint may hit the age limit unless a stored result exists. Always inspect `data_availability` before presenting zeros or empty lists. |
| GET | `/quick-profile/{walletAddress}` | Wallet | A summarised risk profile and exposure to known threats: `overallRisk`, issue counts, and issue tags, plus `data_as_of`. Intended for the wallet report as a compact third-party exposure block, not as a replacement for our on-chain activity, holdings, or movement sections. |

All four calls are GET, HTTPS only, with the `x-api-key` header and a timeout. The planned client reads the key from `WEBACY_API_KEY` and must refuse to start a request if the key is missing.

### `/contracts/...` are not used

`GET /contracts/{contractAddress}` (and the related code-analysis / source-code routes) list EVM chains, plus `hedera` and `robinhood` on the contract-risk page. `sol` is not in that enum. The official page notes that chains the endpoint does not score, including `sol`, are not a valid risk assessment on that route. This integration will not call `/contracts`. The application named Webacy's Contract Risk API; that does not cover Solana, so this plan uses the four endpoints above instead.

### Auth, base URL, and rate limits

- Authenticate with `x-api-key`. Do not use an `Authorization` header. A missing or invalid key returns 401; a key without access to the endpoint returns 403; rate or quota exhaustion returns 429. See https://docs.webacy.com/api-reference/authentication and https://docs.webacy.com/errors.
- Limits apply to the organization, not to each key. The published Demo (free) plan is 500 requests per month, 1 request per second, burst 2. It is documented as not suitable for production. Not every endpoint is included on every plan; an excluded endpoint returns 403. Paid-plan limits and compute-unit (CU) costs for these four endpoints have not been verified against a live account (there is no key in this environment).
- On 429, retry a per-second rate limit after `details.resetAt`. Do not retry a monthly quota or CU allowance until it resets. See https://docs.webacy.com/rate-limits.

## How risk scores will be shown, and their limits

When a Webacy block is wired in (later, behind a flag, after QA):

- Attribute the block as Webacy data. Show `data_as_of` and `checked_at` when present, so a cached result is not mistaken for a fresh check.
- Treat missing, stale, or errored data as **unknown**, never as safe. That follows Webacy's own fail-closed guidance (https://docs.webacy.com/api-reference/introduction). For a paid SolWhale report, unknown means the section is omitted or marked "not checked", not that fulfilment fails.
- Do not present `overallRisk` of 0 as a clean bill of health unless `analyzed` is true.
- Cross-check, do not overwrite, our on-chain mint and freeze facts. If they disagree with `mintable` / `freezable`, show both and say so.
- For holder-analysis, always inspect `data_availability` before presenting zeros or empty lists. An unrecognized value is "analysis unavailable", not a finding.
- Do not ingest or display third-party market pages. Sold output and public pages must not present DexScreener, Jupiter, GeckoTerminal, or DefiLlama data, even if a field appears on a Webacy example payload.
- The report remains a list of flags, not a safety rating. Webacy scores and tags are a second source, not a verdict and not a Webacy or SolWhale Labs endorsement of any token or wallet.
- Cache and credit-budget rules should be decided before any live call.

Until the flag is on and QA has passed a generated sample, public copy must not say that reports include Webacy data.

## Milestones

Dates are in Asia/Nicosia. They match the grant application's "within three weeks of award, once API access is provided" window and the stated completion date of 27 December 2026 (written as 12/27/2026 on the form, assuming an award on 6 December 2026). Nothing here is committed to buyers until QA passes the relevant step.

| Phase | When | What "done" means |
|---|---|---|
| 0. This plan | 28–29 November 2026 | This document is in the public repo and linked from the README. No client, no key, no live calls. |
| 1. Stub client and fixture tests | Week 1 after award, once API access is provided | A client covers the four Solana endpoints, refuses a missing key without a network call, refuses a non-HTTPS base URL, maps 401/403 to auth and 429 to rate-limit, and never puts the key or request URL in exceptions or logs. Tests use recorded fixtures with HTTP mocked. The client is not imported by fulfilment or render. The existing unit suite still passes. |
| 2. Shape check (not live fulfilment) | Still in week 1, only after a key is approved and stored locally (see below) | One successful call (or a documented `data_availability`) per endpoint against a known public mint and a known public wallet. Compare live shapes to fixtures; record differences in this file. Still not wired into fulfilment. |
| 3. Optional report fields behind a flag | Week 2 after award, once API access is provided | An explicit opt-in (config or env, default off) can attach the labelled Webacy section. Fulfilment succeeds if Webacy errors, times out, or is disabled. QA reviews a generated sample with the flag on and off. Rollback is "flag off" plus the previous release commit. |
| 4. Public wording and limited use | Week 3 after award, once API access is provided, target **27 December 2026** | If week 2 passed QA: update the README and `docs/DATA_LICENCES.md` so they no longer say "on-chain data only" without qualification, and list Webacy as an optional third-party source. Consider enabling the flag for paid reports only if a key, a credit budget, and QA are in place. Webacy stays off the critical path. A paid token report and a paid wallet report can be produced with the block present or honestly omitted. |

If the award is later than 6 December 2026, or API access is not provided then, slide every "week N after award" date, including 27 December, by the same amount. Do not claim live usage or sales figures that have not happened.

## API-key handling

- Read the key only from the environment variable `WEBACY_API_KEY`. An optional `WEBACY_BASE_URL` may override the host and must be HTTPS.
- Never commit the key. Never put it in source, fixtures, docs, chat, or logs. Never put it in a query string. Exception text must not include the key or the request URL.
- This repository already ignores `.env`, `.env.*`, `secrets/`, and `*.secret` in `.gitignore`. Keep it that way.
- Server-side only. No browser, Pages site, or mobile client may hold the key.
- A key is not created from this plan. Sign-up and key issue wait for API access at onboarding (or a later explicit decision). Until then, fixture tests must not need a key.

## Testing plan

1. **Now (this branch):** documentation only. No new automated tests are added here because there is no client to test.
2. **With the stub (phase 1):** unit tests against recorded OpenAPI example shapes under a fixtures directory, with HTTP fully mocked. Cover: missing key (no network), non-HTTPS base URL, 401, 429, a 200 body, holder-analysis `data_availability`, and sanitised exceptions. CI stays keyless.
3. **With a key (phase 2):** a manual, operator-only smoke test of the four endpoints on public Solana addresses. Record any schema drift in this file. Do not point fulfilment at live Webacy until phase 3 has a QA pass.
4. **Wired reports (phase 3):** QA reviews HTML and Markdown samples with the flag on and off, including an error/timeout case that still produces a complete on-chain report, and a holder-analysis `unsupported_token_age` case. Confirm mint/freeze disagreements are shown, not overwritten, and that no forbidden third-party market fields appear.

## Open questions

- Credit cost and, if the application is awarded, whether the plan (credits or otherwise) includes these four Solana endpoints. A 403 would mean the endpoint is out of plan; that has to be confirmed at onboarding, before any sold report depends on it.
- Whether every `addresses` / `quick-profile` field (`isContract`, `addressType`, issue `transaction` objects) is populated the same way on `chain=sol`. Unconfirmed until a real Solana response is recorded.
- The published `/quick-profile/{walletAddress}` page has no full 200 example value in the docs retrieved on 28 November 2026; fixture shapes will need a live or schema-assembled example.
- How to present HTTP 202 (`AnalysisPending`) on `/addresses` in a paid report that is generated once and emailed.
- Cache TTL and a monthly credit budget for live fulfilment, including the Demo plan's 500 requests/month cap if that is what is first issued.
- Whether a stored holder-analysis exists for older, well-known mints, or whether that section will often be "unsupported_token_age".
