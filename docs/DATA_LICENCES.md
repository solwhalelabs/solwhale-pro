# Data licences (internal)

Sources considered for sold SolWhale Pro output. Sold path is **on-chain only**.

| Source | Used in sold output? | Terms (checked 28 Nov 2026) | Decision |
|---|---|---|---|
| **Solana public RPC / Helius free plan** | Yes (read-only RPC) | Helius Cloud Services Agreement (28 Sep 2026) s3.2: do not sell, resell or provide the Services; competing-service and individual-vs-business residual risk. Silent on selling analytics *derived from* public chain data. https://www.helius.dev/terms-of-service | **Use**, do not resell RPC or raw Helius responses. QA accepted this if we do not resell the RPC. Fallback: public Solana RPC. |
| **On-chain Raydium SOL/USDC reserves** | Yes (SOL/USD quote and report marks) | Public on-chain pool state, read via RPC. | **Use.** |
| **On-chain Raydium AMM v4 pool reserves** | Yes (token-report spot price, both-sides liquidity, FDV = supply × spot) | Public on-chain pool state, read via RPC (getProgramAccounts + vault balances). Only pools versus SOL or a USD stablecoin are valued. | **Use.** State that other AMMs are not scanned, and that thin or spoofed pools can mis-price a token. |
| **Stablecoin peg ($1 USDC/USDT/PYUSD)** | Yes | A stated peg, not a third-party price feed. | **Use**, and say it is a peg. |
| **DexScreener API** | **No.** Removed from the sold path (Team Manager, 28 Nov 2026). | API Terms 18 Aug 2023: s4 allows commercial use; s1 no competing product; s2 residual ambiguity if fields are re-shown to paying customers. https://docs.dexscreener.com/api/api-terms-and-conditions | **Not used in sold output.** Token-report fields were replaced with on-chain equivalents; 24h volume, buys/sells and price change were dropped (no cheap on-chain equivalent). Do not mention this source in buyer-facing copy. |
| **CoinGecko / GeckoTerminal free API** | not used in sold output | Demo / free tiers have no commercial rights. | **NOT allowed** in sold reports. A leftover helper is not called from the sold path. |
| **DefiLlama free API** | not used | Terms of Use s8: no "resell the data", no "republish the data in any form without permission", no scraping/mirroring for commercial purposes. https://defillama.com/terms | **NOT allowed** without written consent (or paid API, which still bars resale; attribution is appreciated but is not consent). |
| **Jupiter price/lite API** | not used | Licence 3.2(d) forbids sharing API content with third parties (QA finding). https://developers.jup.ag/docs/legal/sdk-api-license-agreement | **NOT allowed.** Removed from all paid paths; test `test_no_jupiter_or_gecko_price_api_in_code` enforces it. (The sibling scanner `solwhale-watch` still has a Jupiter price path; we import only its pure `extract()` function.) |
| **Pyth** | not used | Hermes now needs an API key; free plan is "view-only"; Starter ($500/mo) has display rights, no redistribution; website terms bar extraction of price data. https://app.pyth.com/products , https://www.pyth.network/legal/terms-conditions | **NOT usable** on free terms. Pyth on-chain contracts are permissionless, but their legal terms for commercial redistribution of the values are unclear: FLAG, not used. |

## Low-liquidity / spoofed-pool marks
Token prices from a single DEX pool can be manipulated or meaningless if the pool is thin. Policy implemented:
* wallet reports price only SOL (on-chain) and stables (peg); every other token shows "n/a";
* token reports take a spot price and both-sides liquidity from Raydium AMM v4 reserves versus SOL or a USD stablecoin, and flag `LIQUIDITY_VERY_LOW` (< $10k), `LIQUIDITY_LOW` (< $50k), `LIQ_VS_FDV` (< 1% of FDV), or `NO_MARKET` if no such pool is found;
* 24-hour volume, buys/sells and price change are not reported.
