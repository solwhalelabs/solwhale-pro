# SolWhale Pro

A SolWhale Labs product. On-chain data. Delivered by email.

Paid reports and sampled alerts built on the SolWhale Watch scanner. Orders by email; see https://solwhalelabs.github.io/solwhale-watch-pay/

1. **Wallet intelligence report** (HTML + Markdown) for one Solana address.
2. **Token due-diligence report** (risk flags, not a verdict) for one mint. Price and liquidity come from on-chain pool reserves.
3. **Sampled whale alerts** delivered as a daily email digest, sent by the team. Alerts are email only. Private RSS and signed webhooks are not offered. There is no alerts web page.

Prices, the receiving address, the contact email and the refund text live in `product.json`. The live sales page must render `pay_to` from that file. Reports and digests are emailed by the team; no automatic sending is promised. The public promise is a reply within 24 hours.

Refund policy (exact): No cash refunds. Overpayments are credited as extra reports or alert time. A verified order not delivered within 24h is delivered or credited. Late payments are reviewed by hand. Refund requests are reviewed, with no promise of a refund.

## Run

Python 3.9+, standard library only.

Set `SOLANA_RPC_URL` to an explicit https Solana RPC endpoint first. There is no built-in default; empty or non-https values are refused (plain http only for loopback). The URL is never logged.

    python3 -m solwhale_pro wallet <ADDR> --out reports
    python3 -m solwhale_pro token <MINT> --out reports
    python3 -m solwhale_pro alerts --watch-once --deliver
    python3 -m unittest discover -s tests

See `docs/` for pricing, data licences, and the planned Webacy integration (`docs/WEBACY-INTEGRATION.md`). `LICENSE` is MIT, Copyright (c) 2026 SolWhale Labs.
