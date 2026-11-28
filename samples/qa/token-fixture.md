> **QA FIXTURE** — synthetic data, no live API prices. Licence-safe for review and for a public repo. SOL mark is a stand-in for the on-chain reserve method; stables use the $1 peg. Pool price and liquidity are fixture-shaped on-chain reserves, not a third-party API pull. No Jupiter, GeckoTerminal, DefiLlama or DexScreener data.

# Token due-diligence report: Fixture Token (FIX)

Mint: JEKNVnkbo3jma5nREBBJCDoXFVeKkD56V3xKrvRmWxFG  |  Generated: 2026-11-28 12:00 UTC (FIXTURE)  |  Data: fixture RPC (no network) (synthetic fixture, no network)

> This is a list of risk flags from public data, NOT a safety rating. A token with no flags can still be a scam; a token with flags may still be legitimate. Section 7 lists what was not checked. Informational analysis of public blockchain data. Not financial, investment, legal or tax advice. No profit is promised or implied, and nothing here says any token or wallet is safe. Data may be incomplete or wrong; verify independently before acting.

## 1. Risk flags

- **HIGH** `MINT_AUTHORITY_ACTIVE`: Mint authority is NOT renounced (FHi3..kaSy): new supply can be created, diluting holders.
- **INFO** `NO_FREEZE_AUTHORITY`: No freeze authority is set.
- **MED** `CONCENTRATION_MED`: Top 10 non-program holders own 30.0% of supply.
- **HIGH** `WHALE_TOP1`: Single largest non-program holder owns 25.0% of supply.
- **HIGH** `LIQUIDITY_VERY_LOW`: Total on-chain pool liquidity is $8,000 (< $10k): large trades will move the price a lot and exits may be impossible. Thin or spoofed pools can mis-price a token.
- **MED** `LIQ_VS_FDV`: Liquidity is 0.80% of fully diluted value (< 1%).
- **MED** `LARGE_HOLDER_MOVES`: 1 move(s) of >= 1% of supply on top holders' accounts in the last 30 days (see table).

## 2. Mint facts (on-chain)

- Token program: SPL Token  /  Decimals: 6  /  Supply: 1,000,000.00
- Mint authority: FHi3eoyhRtJLDMJwtzfHAr4cFWVyuaVZjvaBLH63kaSy
- Freeze authority: none
- Token-2022 extensions: none

## 3. Holder concentration (top 20 token accounts)

- Top 1 / 5 / 10 holders (all): 25.0% / 50.0% / 50.0% of supply
- Excluding program/PDA-controlled accounts (pools, vaults, burn): 25.0% / 30.0% / 30.0%

| # | Owner | Type | % of supply |
|---|---|---|---|
| 1 | [FHi3..kaSy](https://solscan.io/account/FHi3eoyhRtJLDMJwtzfHAr4cFWVyuaVZjvaBLH63kaSy) | wallet | 25.00% |
| 2 | [Raydium AMM authority](https://solscan.io/account/5Q544fKrFoe6tsEbD7S8EmxGTJYAKtTVhAW5Q5pge4j1) | Raydium AMM authority | 20.00% |
| 3 | [DezX..B263](https://solscan.io/account/DezXAZ8z7PnrnRJjz3wXBoRgixCa6xjnB7YaB1pPB263) | wallet | 5.00% |

Owners are grouped from the 20 largest token accounts only. 'wallet' only means a normal keypair address: it may be an exchange, custodian, market maker or team wallet. 'PDA-controlled' is inferred (address is off the ed25519 curve or owned by a program) and usually means a pool/vault, but can also be a team vesting/treasury program.

## 4. Liquidity and market (on-chain pool reserves)

- Priced pools found: 1 on Raydium AMM v4
- Total liquidity (both sides of reserves): $8,000; deepest pool: $8,000 on Raydium AMM v4 vs USDC
- Spot price: 1 USD  /  Fully diluted value (supply × spot): $1,000,000

Price and liquidity are spot marks from on-chain pool reserves at generation time, using the on-chain SOL/USD rate (or a $1 stablecoin peg) for the quote side. Thin or spoofed pools can badly mis-price a token. 24-hour volume, buys/sells and price change are not computed.

## 5. Age

- Earliest on-chain activity for the mint: 2026-10-19 12:00 UTC (complete history seen); about 40.0 days ago

## 6. Large moves by top holders

Transfers of >= 0.1% of supply among the last 8 transactions on the token accounts of the five largest non-program holders (older activity not scanned).

| Time (UTC) | Holder | Change (tokens) | % of supply | Tx |
|---|---|---|---|---|
| 2026-11-20 02:00 | [FHi3..kaSy](https://solscan.io/account/FHi3eoyhRtJLDMJwtzfHAr4cFWVyuaVZjvaBLH63kaSy) | -20,000.00 | 2.00% | [FixtureS..](https://solscan.io/tx/FixtureSig111111111111111111111111111111111111111111111111111111111111111111) |

## 7. What was NOT checked

- Whether liquidity-pool (LP) tokens are burned or locked: the main rug-pull check for pooled tokens. Verify separately.
- Honeypot / sell simulation: we did not simulate a buy or sell, so we cannot say the token can be sold.
- Token metadata mutability and update authority (Metaplex).
- Insider / bundled / sniper wallet clustering and wash trading.
- Off-chain factors: team identity, website, socials, audits, and contract source/upgradeability of related programs.
- Holders beyond the 20 largest token accounts (RPC limit); holder count is not available from public RPC.
- Historical price, volume manipulation, and liquidity changes over time.
- 24-hour volume, buys/sells and price change: not computed (would need a full trade scan).
- Pools on AMMs other than Raydium AMM v4, and pools not quoted in SOL or a USD stablecoin.

## 8. Sources

- Solana RPC: mint account, largest token accounts, transactions (fixture).
- On-chain pool reserves: synthetic Raydium AMM v4 pool versus USDC (fixture, no network).

> Informational analysis of public blockchain data. Not financial, investment, legal or tax advice. No profit is promised or implied, and nothing here says any token or wallet is safe. Data may be incomplete or wrong; verify independently before acting.
