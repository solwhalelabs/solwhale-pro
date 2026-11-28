# Samples

## For QA review (licence-safe) — use these
`samples/qa/` is synthetic fixture output, generated with no network and no third-party price APIs.

| File | What it shows |
|---|---|
| `qa/wallet-fixture.html` and `.md` | Wallet report format: activity, holdings, a large SOL movement, counterparties, partial PnL section. SOL marked at a stand-in $100 (the live product uses the on-chain Raydium SOL/USDC reserve method); USDC at the $1 peg; other tokens unpriced. |
| `qa/token-fixture.html` and `.md` | Token report format: HIGH mint-authority and whale-concentration flags, holder table, on-chain pool price and liquidity (synthetic Raydium AMM v4 reserves, not a live pull), "what was not checked". Synthetic mint (not a live famous token). Age is 40 days before the 2026-11-28 12:00 UTC stamp. |

These are the reports QA should review for honest claims and licence safety. They contain no Jupiter, GeckoTerminal, DefiLlama or DexScreener content.

## Live working copies — do not publish
`samples/live/` holds reports generated against mainnet on 28 Nov 2026. They are not the review set and must not be published. Some older copies may still contain third-party market marks.
