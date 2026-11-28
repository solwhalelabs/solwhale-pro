"""Price sources for paid reports.

Policy (see docs/DATA_LICENCES.md): Jupiter prices are NEVER used (licence 3.2(d)). Sold path is on-chain only:
  * SOL/USD is derived from the reserves of the Raydium SOL/USDC AMM pool read from the chain via RPC;
  * USDC / USDT / PYUSD are valued at a 1.00 USD peg (an assumption, stated in every report);
  * token-report price and liquidity come from Raydium AMM v4 pool reserves versus SOL or those stables;
  * wallet reports leave every other token UNPRICED (amount shown, no USD value).
GeckoTerminal / CoinGecko free tiers and DefiLlama free endpoints are not used: their terms do not grant
commercial use or republication.
"""
import base64, json, os, time, urllib.request

from .rpc import b58encode

WSOL = "So11111111111111111111111111111111111111112"
STABLES = {
    "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v": "USDC",
    "Es9vMFrzaCERmJfrF4H2FYD4KCoNkY11McCe8BenwNYB": "USDT",
    "2b1kV6DkPAnxd5ixfnxCpjxmKwqjjaYmCZfHsFu24GXo": "PYUSD",
}
# Raydium AMM v4 SOL/USDC pool (account layout: baseVault@336, quoteVault@368, baseMint@400, quoteMint@432)
RAYDIUM_SOL_USDC_POOL = "58oQChx4yWmvKdwLLZzBi4ChoCc2fqCUWBkwMihLYQo2"
RAYDIUM_V4_PROGRAM = "675kPX9MHTjS2zt1qfr1NYHuzeLXfQM9H24wFSUt1Mp8"
SOL_VAULT = "DQyrAcCrDXQ7NeoqGgDCZwBvWDcYmFCjSb9JtteuvPpz"
USDC_VAULT = "HLmqeL62xR1QoZ1HKKbXRrdN1p3phKpxRMb2VVopvBBz"
RAYDIUM_V4_SIZE = 752
OFF_BASE_VAULT, OFF_QUOTE_VAULT = 336, 368
OFF_BASE_MINT, OFF_QUOTE_MINT = 400, 432
DEXSCREENER = "https://api.dexscreener.com/tokens/v1/solana/"  # not used on the sold path


def sol_usd_from_reserves(sol_reserve, usdc_reserve):
    if not sol_reserve or sol_reserve <= 0 or usdc_reserve is None or usdc_reserve <= 0:
        return None
    return usdc_reserve / sol_reserve


def _bal(rpc, vault):
    r = rpc.call("getTokenAccountBalance", [vault], soft=True)
    try:
        return float(r["value"]["uiAmountString"])
    except (TypeError, KeyError, ValueError):
        return None


class Pricer:
    def __init__(self, rpc, mode=None):
        self.rpc = rpc
        self.mode = (mode or os.environ.get("PRICE_MODE") or "onchain").lower()
        if self.mode != "onchain":
            raise ValueError("PRICE_MODE other than 'onchain' is disabled on the sold path "
                             "(DexScreener and other third-party price APIs cannot be used)")
        self._sol = None
        self._cache = {}
        self.liq = {}   # mint -> liquidity (USD) of the pool used for a dexscreener mark
        self.sources_used = set()

    def sol_usd(self):
        if self._sol is None:
            p = sol_usd_from_reserves(_bal(self.rpc, SOL_VAULT), _bal(self.rpc, USDC_VAULT))
            self._sol = p if p else 0.0
        if self._sol:
            self.sources_used.add("sol_onchain")
        return self._sol or None

    def usd(self, mint):
        """USD price per token or None (unpriced)."""
        if mint == WSOL or mint == "SOL":
            return self.sol_usd()
        if mint in STABLES:
            self.sources_used.add("stable_peg")
            return 1.0
        return None

    def _dex_price(self, mint):
        raise RuntimeError("DexScreener is disabled on every sold path")

    def notes(self):
        n = []
        if "sol_onchain" in self.sources_used:
            n.append("SOL/USD derived on-chain from Raydium SOL/USDC pool reserves (spot, approximate).")
        if "stable_peg" in self.sources_used:
            n.append("USDC/USDT/PYUSD valued at an assumed 1.00 USD peg.")
        n.append("Other tokens are not priced in wallet reports (no USD value shown).")
        return n


def _raw_account_data(data):
    if not data:
        return None
    if isinstance(data, list) and data:
        try:
            return base64.b64decode(data[0])
        except (ValueError, TypeError):
            return None
    if isinstance(data, str):
        try:
            return base64.b64decode(data)
        except (ValueError, TypeError):
            return None
    return None


def parse_raydium_v4(pubkey, raw):
    """Parse a Raydium AMM v4 pool account (752-byte layout)."""
    if not raw or len(raw) < OFF_QUOTE_MINT + 32:
        return None
    return {
        "pool": pubkey,
        "program": "Raydium AMM v4",
        "base_vault": b58encode(raw[OFF_BASE_VAULT:OFF_QUOTE_VAULT]),
        "quote_vault": b58encode(raw[OFF_QUOTE_VAULT:OFF_BASE_MINT]),
        "base_mint": b58encode(raw[OFF_BASE_MINT:OFF_QUOTE_MINT]),
        "quote_mint": b58encode(raw[OFF_QUOTE_MINT:OFF_QUOTE_MINT + 32]),
    }


def _ui_amount_and_mint(acct):
    info = (((acct or {}).get("data") or {}).get("parsed") or {}).get("info") or {}
    ta = info.get("tokenAmount") or {}
    ui = ta.get("uiAmountString")
    if ui is None:
        ui = ta.get("uiAmount")
    try:
        ui = float(ui)
    except (TypeError, ValueError):
        ui = None
    return ui, info.get("mint")


def quote_usd(mint, sol_usd):
    if mint == WSOL:
        return sol_usd
    if mint in STABLES:
        return 1.0
    return None


def find_raydium_v4_pools(rpc, mint):
    """Discover Raydium AMM v4 pools where `mint` is base or quote. Empty list on RPC failure."""
    found = {}
    for offset in (OFF_BASE_MINT, OFF_QUOTE_MINT):
        accs = rpc.program_accounts(
            RAYDIUM_V4_PROGRAM,
            filters=[{"dataSize": RAYDIUM_V4_SIZE}, {"memcmp": {"offset": offset, "bytes": mint}}],
        )
        for a in accs or []:
            pk = a.get("pubkey")
            raw = _raw_account_data((a.get("account") or {}).get("data"))
            parsed = parse_raydium_v4(pk, raw)
            if parsed and mint in (parsed["base_mint"], parsed["quote_mint"]):
                found[pk] = parsed
    return list(found.values())


def fetch_onchain_market(rpc, mint, supply_ui=None, sol_usd=None):
    """Price and liquidity for a mint from on-chain Raydium AMM v4 reserves.

    Only pools versus SOL or a USD stablecoin are valued. 24h volume, buys/sells and
    price change have no cheap on-chain equivalent and are not returned.
    Returns {"pools": 0, ...} if none found, or None if the RPC call failed.
    """
    try:
        pools = find_raydium_v4_pools(rpc, mint)
    except Exception:
        return None
    if pools is None:
        return None
    if sol_usd is None:
        try:
            sol_usd = Pricer(rpc).sol_usd()
        except Exception:
            sol_usd = None
    if not pools:
        return {"pools": 0, "total_liq": 0.0, "price": None, "fdv": None, "rows": [], "programs": []}
    vaults = []
    for p in pools:
        vaults.extend([p["base_vault"], p["quote_vault"]])
    try:
        infos = rpc.multiple_accounts(vaults)
    except Exception:
        return None
    by_vault = {v: _ui_amount_and_mint(i) for v, i in zip(vaults, infos or [None] * len(vaults))}
    rows = []
    for p in pools:
        base_ui, base_m = by_vault.get(p["base_vault"], (None, None))
        quote_ui, quote_m = by_vault.get(p["quote_vault"], (None, None))
        base_m = base_m or p["base_mint"]
        quote_m = quote_m or p["quote_mint"]
        if base_ui is None or quote_ui is None or base_ui <= 0 or quote_ui <= 0:
            continue
        subject_is_base = p["base_mint"] == mint
        other_mint = p["quote_mint"] if subject_is_base else p["base_mint"]
        other_usd = quote_usd(other_mint, sol_usd)
        if other_usd is None:
            continue  # no USD equivalent without pricing a non-SOL, non-stable pair
        subject_ui = base_ui if subject_is_base else quote_ui
        other_ui = quote_ui if subject_is_base else base_ui
        price = (other_ui * other_usd) / subject_ui
        liq = subject_ui * price + other_ui * other_usd
        other_sym = "SOL" if other_mint == WSOL else STABLES.get(other_mint, other_mint)
        rows.append({
            "pool": p["pool"], "program": p["program"], "quote": other_sym, "quote_mint": other_mint,
            "price": price, "liq": liq, "subject_reserve": subject_ui, "other_reserve": other_ui,
        })
    rows.sort(key=lambda r: -r["liq"])
    total = sum(r["liq"] for r in rows)
    price = rows[0]["price"] if rows else None
    fdv = (supply_ui * price) if (price is not None and supply_ui is not None) else None
    return {
        "pools": len(rows),
        "total_liq": total,
        "top_liq": rows[0]["liq"] if rows else 0.0,
        "top_program": rows[0]["program"] if rows else None,
        "top_pool": rows[0]["pool"] if rows else None,
        "quote": rows[0]["quote"] if rows else None,
        "price": price,
        "fdv": fdv,
        "rows": rows,
        "programs": sorted({r["program"] for r in rows}),
    }

