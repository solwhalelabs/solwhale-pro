"""Token due-diligence analysis. Risk FLAGS only: this is never a safety verdict."""
import datetime as dt
import json, os, urllib.request
from collections import defaultdict

from .labels import ADDRESS_LABELS, KNOWN_TOKENS, addr_name, short
from .rpc import SYSTEM_PROGRAM, TOKEN_2022_PROGRAM, TOKEN_PROGRAM, Rpc, RpcError, is_pubkey
from . import prices as pricesmod

DEXSCREENER = "https://api.dexscreener.com/tokens/v1/solana/"  # not called on the sold path
P25519 = 2 ** 255 - 19
D25519 = (-121665 * pow(121666, -1, P25519)) % P25519
B58 = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
RISKY_EXT = {"permanentDelegate": "permanent delegate (can move/burn any holder's tokens)",
             "transferHook": "transfer hook (custom program runs on every transfer)",
             "nonTransferable": "non-transferable token",
             "confidentialTransferMint": "confidential transfers enabled (balances may be hidden)",
             "pausableConfig": "pausable (authority can halt transfers)"}


def b58decode(s):
    n = 0
    for c in s:
        n = n * 58 + B58.index(c)
    raw = n.to_bytes((n.bit_length() + 7) // 8, "big")
    return b"\0" * (len(s) - len(s.lstrip("1"))) + raw


def on_curve(addr):
    """True if the 32-byte key is a valid ed25519 point (a normal wallet key); False => PDA/program-controlled."""
    b = bytearray(b58decode(addr).rjust(32, b"\0"))
    y = int.from_bytes(b, "little") & ((1 << 255) - 1)
    if y >= P25519:
        return False
    num, den = (y * y - 1) % P25519, (D25519 * y * y + 1) % P25519
    x2 = num * pow(den, -1, P25519) % P25519
    if x2 == 0:
        return True
    return pow(x2, (P25519 - 1) // 2, P25519) == 1


def parse_mint(acct):
    """-> dict of on-chain mint facts from a jsonParsed getAccountInfo value."""
    if not acct:
        return None
    parsed = (acct.get("data") or {}).get("parsed") if isinstance(acct.get("data"), dict) else None
    if not parsed or parsed.get("type") != "mint":
        return {"is_mint": False, "owner": acct.get("owner")}
    info = parsed["info"]
    exts = {e.get("extension"): e.get("state") for e in info.get("extensions", []) or []}
    return {"is_mint": True, "program": "Token-2022" if acct.get("owner") == TOKEN_2022_PROGRAM else "SPL Token",
            "decimals": info.get("decimals"), "supply": int(info.get("supply", "0")),
            "mint_authority": info.get("mintAuthority"), "freeze_authority": info.get("freezeAuthority"),
            "extensions": exts, "owner": acct.get("owner")}


def concentration(holders, supply_raw):
    """holders: list of {owner, raw, program_controlled}. Returns percentages of total supply."""
    if not supply_raw:
        return {}
    by_owner = defaultdict(lambda: {"raw": 0, "pc": False})
    for h in holders:
        by_owner[h["owner"]]["raw"] += h["raw"]
        by_owner[h["owner"]]["pc"] = h["program_controlled"]
    rows = sorted(({"owner": o, **v, "pct": 100.0 * v["raw"] / supply_raw} for o, v in by_owner.items()),
                  key=lambda r: -r["raw"])
    wallets = [r for r in rows if not r["pc"]]
    pct = lambda lst, n: sum(r["pct"] for r in lst[:n])
    return {"rows": rows, "top1": pct(rows, 1), "top5": pct(rows, 5), "top10": pct(rows, 10), "top_all": pct(rows, 99),
            "w_top1": pct(wallets, 1), "w_top5": pct(wallets, 5), "w_top10": pct(wallets, 10)}


def parse_dex(pairs, mint):
    pairs = [p for p in pairs or [] if (p.get("baseToken") or {}).get("address") == mint or
             (p.get("quoteToken") or {}).get("address") == mint]
    liq = lambda p: float((p.get("liquidity") or {}).get("usd") or 0)
    pairs.sort(key=lambda p: -liq(p))
    if not pairs:
        return {"pairs": 0}
    top = pairs[0]
    created = [p["pairCreatedAt"] for p in pairs if p.get("pairCreatedAt")]
    base = top.get("baseToken") or {}
    return {"pairs": len(pairs), "total_liq": sum(liq(p) for p in pairs), "top_liq": liq(top),
            "top_dex": top.get("dexId"), "top_pair": top.get("pairAddress"), "top_url": top.get("url"),
            "quote": (top.get("quoteToken") or {}).get("symbol"), "price": top.get("priceUsd"),
            "fdv": top.get("fdv"), "mcap": top.get("marketCap"),
            "vol24": (top.get("volume") or {}).get("h24"),
            "buys24": ((top.get("txns") or {}).get("h24") or {}).get("buys"),
            "sells24": ((top.get("txns") or {}).get("h24") or {}).get("sells"),
            "chg24": (top.get("priceChange") or {}).get("h24"),
            "oldest_pair_ms": min(created) if created else None,
            "name": base.get("name") if base.get("address") == mint else (top.get("quoteToken") or {}).get("name"),
            "symbol": base.get("symbol") if base.get("address") == mint else (top.get("quoteToken") or {}).get("symbol"),
            "dexes": sorted({p.get("dexId") for p in pairs if p.get("dexId")})}


def fetch_dex(mint):
    raise RuntimeError("DexScreener is disabled on every sold path")


def fetch_gecko_operator_only(mint):
    raise RuntimeError("GeckoTerminal is disabled on every sold path")


def make_flags(mint_info, conc, market, age_days, moves):
    f = []
    add = lambda lvl, code, txt: f.append({"level": lvl, "code": code, "text": txt})
    if not mint_info or not mint_info.get("is_mint"):
        add("HIGH", "NOT_A_MINT", "The address is not an SPL token mint account.")
        return f
    if mint_info["mint_authority"]:
        add("HIGH", "MINT_AUTHORITY_ACTIVE", f"Mint authority is NOT renounced ({short(mint_info['mint_authority'])}): "
            "new supply can be created, diluting holders.")
    else:
        add("INFO", "MINT_AUTHORITY_RENOUNCED", "Mint authority is renounced (supply cannot be increased by minting).")
    if mint_info["freeze_authority"]:
        add("MED", "FREEZE_AUTHORITY_ACTIVE", f"Freeze authority is set ({short(mint_info['freeze_authority'])}): "
            "token accounts can be frozen by that key.")
    else:
        add("INFO", "NO_FREEZE_AUTHORITY", "No freeze authority is set.")
    for e, st in mint_info["extensions"].items():
        if e in RISKY_EXT:
            add("HIGH" if e in ("permanentDelegate", "transferHook", "nonTransferable") else "MED", "EXT_" + e.upper(),
                f"Token-2022 extension: {RISKY_EXT[e]}.")
        if e == "transferFeeConfig":
            bps = ((st or {}).get("newerTransferFee") or {}).get("transferFeeBasisPoints", 0)
            if bps:
                add("MED", "TRANSFER_FEE", f"Token-2022 transfer fee configured ({bps} bps = {bps / 100:.2f}% per transfer).")
    if conc:
        if conc["w_top10"] >= 50:
            add("HIGH", "CONCENTRATION_HIGH", f"Top 10 non-program holders own {conc['w_top10']:.1f}% of supply.")
        elif conc["w_top10"] >= 30:
            add("MED", "CONCENTRATION_MED", f"Top 10 non-program holders own {conc['w_top10']:.1f}% of supply.")
        if conc["w_top1"] >= 20:
            add("HIGH", "WHALE_TOP1", f"Single largest non-program holder owns {conc['w_top1']:.1f}% of supply.")
        elif conc["w_top1"] >= 10:
            add("MED", "WHALE_TOP1", f"Single largest non-program holder owns {conc['w_top1']:.1f}% of supply.")
    if market is None:
        add("INFO", "LIQUIDITY_UNKNOWN", "On-chain pool reserves could not be fetched (RPC).")
    elif market.get("pools", 0) == 0:
        add("HIGH", "NO_MARKET", "No Raydium AMM v4 pool versus SOL or a USD stablecoin was found on-chain. "
            "Pools on other AMMs are not scanned.")
    else:
        if market["total_liq"] < 10_000:
            add("HIGH", "LIQUIDITY_VERY_LOW", f"Total on-chain pool liquidity is ${market['total_liq']:,.0f} (< $10k): "
                "large trades will move the price a lot and exits may be impossible. Thin or spoofed pools can mis-price a token.")
        elif market["total_liq"] < 50_000:
            add("MED", "LIQUIDITY_LOW", f"Total on-chain pool liquidity is ${market['total_liq']:,.0f} (< $50k).")
        if market.get("fdv") and market["total_liq"] and market["total_liq"] / float(market["fdv"]) < 0.01:
            add("MED", "LIQ_VS_FDV", f"Liquidity is {100 * market['total_liq'] / float(market['fdv']):.2f}% of fully diluted value (< 1%).")
    cutoff = dt.datetime.now(dt.timezone.utc).timestamp() - 30 * 86400
    big = [m for m in moves if m["pct"] >= 1.0 and (m.get("time") or 0) >= cutoff]
    if big:
        add("MED", "LARGE_HOLDER_MOVES", f"{len(big)} move(s) of >= 1% of supply on top holders' accounts in the last 30 days (see table).")
    if age_days is not None and age_days < 1 and not any(x["code"] == "VERY_NEW" for x in f):
        add("HIGH", "VERY_NEW", f"First on-chain activity for this mint was only {age_days * 24:.1f} hours ago.")
    elif age_days is not None and age_days < 7 and not any(x["code"] in ("NEW", "VERY_NEW") for x in f):
        add("MED", "NEW", f"First on-chain activity for this mint was {age_days:.1f} days ago.")
    return f


NOT_CHECKED = [
    "Whether liquidity-pool (LP) tokens are burned or locked: the main rug-pull check for pooled tokens. Verify separately.",
    "Honeypot / sell simulation: we did not simulate a buy or sell, so we cannot say the token can be sold.",
    "Token metadata mutability and update authority (Metaplex).",
    "Insider / bundled / sniper wallet clustering and wash trading.",
    "Off-chain factors: team identity, website, socials, audits, and contract source/upgradeability of related programs.",
    "Holders beyond the 20 largest token accounts (RPC limit); holder count is not available from the free Solana RPC.",
    "Historical price, volume manipulation, and liquidity changes over time.",
    "24-hour volume, buys/sells and price change: not computed (would need a full trade scan).",
    "Pools on AMMs other than Raydium AMM v4, and pools not quoted in SOL or a USD stablecoin.",
]


def build_token_report(mint, rpc=None, move_threshold_pct=0.1, now=None):
    if not is_pubkey(mint):
        raise ValueError("not a valid Solana address (base58, 32 bytes)")
    rpc = rpc or Rpc()
    mi = parse_mint(rpc.account(mint))
    out = {"mint": mint, "info": mi, "rpc_label": rpc.label,
           "generated": (now or dt.datetime.now(dt.timezone.utc)).strftime("%Y-%m-%d %H:%M UTC"),
           "not_checked": list(NOT_CHECKED), "sources": [], "operator_only": False,
           "dex_enabled": False, "dex": None}
    out["sources"].append("Solana RPC: mint account, largest token accounts, transactions")
    if not mi or not mi["is_mint"]:
        out.update({"conc": None, "market": None, "moves": [], "age": None})
        out["flags"] = make_flags(mi, None, None, None, [])
        return out
    # holders
    conc, holders = None, []
    la = rpc.call("getTokenLargestAccounts", [mint], soft=True)
    accts = (la or {}).get("value") or []
    if accts:
        infos = rpc.multiple_accounts([a["address"] for a in accts])
        owners = []
        for a, i in zip(accts, infos):
            info = (((i or {}).get("data") or {}).get("parsed") or {}).get("info", {}) if i else {}
            owners.append(info.get("owner"))
        ow_accts = rpc.multiple_accounts(sorted({o for o in owners if o}))
        ow_map = {o: a for o, a in zip(sorted({o for o in owners if o}), ow_accts)}
        for a, o in zip(accts, owners):
            if not o:
                continue
            pc = (not on_curve(o)) or (ow_map.get(o) is not None and ow_map[o].get("owner") != SYSTEM_PROGRAM) \
                or o in ADDRESS_LABELS
            holders.append({"owner": o, "token_account": a["address"], "raw": int(a["amount"]), "program_controlled": pc})
        conc = concentration(holders, mi["supply"])
        for r in (conc or {}).get("rows", []):
            r["label"] = ADDRESS_LABELS.get(r["owner"])
    else:
        out["not_checked"].append("Holder distribution: getTokenLargestAccounts was unavailable on this RPC.")
    out["conc"] = conc
    # liquidity / price: on-chain Raydium AMM v4 reserves only (sold path never calls DexScreener)
    supply_ui = mi["supply"] / (10 ** (mi["decimals"] or 0)) if mi.get("supply") is not None else None
    market = pricesmod.fetch_onchain_market(rpc, mint, supply_ui=supply_ui)
    out["market"] = market
    out["sources"].append("On-chain pool reserves: Raydium AMM v4 pools versus SOL or USDC/USDT/PYUSD; "
                          "SOL/USD from Raydium SOL/USDC reserves; stables at a $1 peg.")
    # age from chain
    age = {"first_seen": None, "exact": False}
    before, oldest, pages = None, None, 0
    while pages < 3:
        sg = rpc.signatures(mint, limit=1000, before=before)
        pages += 1
        if not sg:
            age["exact"] = oldest is not None
            break
        oldest = sg[-1]
        before = sg[-1]["signature"]
        if len(sg) < 1000:
            age["exact"] = True
            break
    if oldest and oldest.get("blockTime"):
        age["first_seen"] = oldest["blockTime"]
    out["age"] = age
    age_days = ((dt.datetime.now(dt.timezone.utc).timestamp() - age["first_seen"]) / 86400
                if age["first_seen"] and age["exact"] else None)
    # large holder moves
    moves = []
    top_w = [h for h in sorted(holders, key=lambda h: -h["raw"]) if not h["program_controlled"]][:5]
    supply_ui = mi["supply"] / (10 ** (mi["decimals"] or 0))
    for h in top_w:
        for s in rpc.signatures(h["token_account"], limit=8):
            tx = rpc.transaction(s["signature"])
            d = token_account_delta(tx, h["token_account"], mi["decimals"] or 0)
            if d and supply_ui and abs(d) / supply_ui * 100 >= move_threshold_pct:
                moves.append({"holder": h["owner"], "delta": d, "pct": abs(d) / supply_ui * 100,
                              "time": (tx or {}).get("blockTime"), "sig": s["signature"], "ok": s.get("err") is None})
    moves.sort(key=lambda m: -(m["time"] or 0))
    out["moves"] = moves[:15]
    out["flags"] = make_flags(mi, conc, market, age_days, out["moves"])
    out["age_days"] = age_days
    if age["first_seen"] and not age["exact"]:
        out["not_checked"].append("Exact creation date: the mint has >3,000 transactions, so only the oldest of the "
                                  "most recent 3,000 was seen (token is at least that old).")
    out["rpc_calls"] = rpc.calls
    return out


def token_account_delta(tx, token_account, decimals):
    if not tx or not tx.get("meta"):
        return None
    keys = [k["pubkey"] if isinstance(k, dict) else k for k in tx["transaction"]["message"]["accountKeys"]]
    if token_account not in keys:
        return None
    idx = keys.index(token_account)

    def amt(lst):
        for b in lst or []:
            if b.get("accountIndex") == idx:
                return float((b.get("uiTokenAmount") or {}).get("uiAmountString") or 0)
        return 0.0
    return amt(tx["meta"].get("postTokenBalances")) - amt(tx["meta"].get("preTokenBalances"))
