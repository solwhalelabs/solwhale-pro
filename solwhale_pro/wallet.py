"""Wallet-intelligence analysis. Pure functions (testable on fixtures) + a fetch orchestrator."""
import datetime as dt
from collections import defaultdict

from .labels import PROGRAM_NAMES, addr_name, token_name
from .prices import STABLES, WSOL, Pricer
from .rpc import SYSTEM_PROGRAM, TOKEN_2022_PROGRAM, TOKEN_PROGRAM, Rpc, RpcError, is_pubkey

LAMPORTS = 1_000_000_000
DUST_SOL = 0.001


def _keys(tx):
    return [k["pubkey"] if isinstance(k, dict) else k for k in tx["transaction"]["message"]["accountKeys"]]


def parse_tx(tx, wallet):
    """Reduce one jsonParsed transaction to what this wallet did. Returns None if unusable."""
    if not tx or not tx.get("meta"):
        return None
    meta, keys = tx["meta"], _keys(tx)
    if wallet not in keys and not any(b.get("owner") == wallet for b in (meta.get("preTokenBalances") or []) +
                                      (meta.get("postTokenBalances") or [])):
        return None
    pre, post = meta.get("preBalances") or [], meta.get("postBalances") or []
    if len(pre) != len(keys) or len(post) != len(keys):
        return None
    ok = meta.get("err") is None
    fee = meta.get("fee", 0)
    payer = keys[0]
    deltas = [post[i] - pre[i] for i in range(len(keys))]
    sol_delta = 0
    if wallet in keys:
        i = keys.index(wallet)
        sol_delta = deltas[i] + (fee if (wallet == payer) else 0)  # exclude the fee itself
    tok = defaultdict(float)          # mint -> wallet net delta
    owner_tok = defaultdict(lambda: defaultdict(float))  # mint -> owner -> delta
    for side, lst, sign in (("pre", meta.get("preTokenBalances") or [], -1), ("post", meta.get("postTokenBalances") or [], 1)):
        for b in lst:
            owner = b.get("owner") or ""
            v = float((b.get("uiTokenAmount") or {}).get("uiAmountString") or 0)
            owner_tok[b["mint"]][owner] += sign * v
            if owner == wallet:
                tok[b["mint"]] += sign * v
    tok = {m: round(v, 9) for m, v in tok.items() if abs(v) > 0}
    # counterparties: opposite-sign movers
    cps = []
    if abs(sol_delta) / LAMPORTS >= DUST_SOL:
        want_neg = sol_delta > 0
        cand = [(deltas[i], keys[i]) for i in range(len(keys)) if keys[i] != wallet and
                ((deltas[i] < 0) if want_neg else (deltas[i] > 0))]
        if cand:
            d, a = (min(cand) if want_neg else max(cand))
            cps.append({"asset": "SOL", "mint": WSOL, "cp": a, "amount": abs(sol_delta) / LAMPORTS,
                        "dir": "in" if sol_delta > 0 else "out"})
    for mint, d in tok.items():
        others = [(v, o) for o, v in owner_tok[mint].items() if o != wallet and o and ((v < 0) if d > 0 else (v > 0))]
        if others:
            v, o = (min(others) if d > 0 else max(others))
            cps.append({"asset": token_name(mint), "mint": mint, "cp": o, "amount": abs(d), "dir": "in" if d > 0 else "out"})
    progs = []
    for ix in tx["transaction"]["message"].get("instructions", []):
        p = ix.get("programId")
        if p and p not in progs:
            progs.append(p)
    return {"sig": tx["transaction"]["signatures"][0], "time": tx.get("blockTime"), "slot": tx.get("slot"), "ok": ok,
            "fee_sol": fee / LAMPORTS if wallet == payer else 0.0, "sol_delta": sol_delta / LAMPORTS,
            "tok": tok, "cps": cps, "programs": progs, "is_payer": wallet == payer}


def realized_pnl(parsed_txs):
    """Average-cost realized PnL for trades of ONE non-stable token against stablecoins (peg = 1 USD).

    Only swaps with exactly one non-stable/non-SOL token and a stablecoin leg on the other side are valued.
    Everything else is counted in `skipped_swaps`. Chronological (oldest first) input expected.
    """
    pos = defaultdict(lambda: {"qty": 0.0, "cost": 0.0, "bought_qty": 0.0, "bought_usd": 0.0, "sold_qty": 0.0,
                               "sold_usd": 0.0, "realized": 0.0, "unmatched_sold_qty": 0.0, "trades": 0})
    skipped = 0
    for t in parsed_txs:
        if not t["ok"]:
            continue
        stable = sum(v for m, v in t["tok"].items() if m in STABLES)
        other = {m: v for m, v in t["tok"].items() if m not in STABLES and m != WSOL and abs(v) > 0}
        if not other:
            continue
        if len(other) != 1 or abs(stable) < 0.01:
            skipped += 1   # swap against SOL / several tokens / plain transfer: not valued
            continue
        mint, q = next(iter(other.items()))
        p = pos[mint]
        if q > 0 and stable < 0:   # buy
            usd = -stable
            p["qty"] += q; p["cost"] += usd; p["bought_qty"] += q; p["bought_usd"] += usd; p["trades"] += 1
        elif q < 0 and stable > 0:  # sell
            sold = -q
            matched = min(sold, p["qty"])
            avg = p["cost"] / p["qty"] if p["qty"] > 0 else 0.0
            if matched > 0:
                proceeds = stable * (matched / sold)
                p["realized"] += proceeds - avg * matched
                p["cost"] -= avg * matched; p["qty"] -= matched
            p["unmatched_sold_qty"] += sold - matched
            p["sold_qty"] += sold; p["sold_usd"] += stable; p["trades"] += 1
        else:
            skipped += 1
    return {"positions": dict(pos), "skipped_swaps": skipped}


def analyze(wallet, acct, sol_lamports, token_accts, sigs, parsed, pricer, requested_limit):
    """Assemble the report dict (no network)."""
    sol = sol_lamports / LAMPORTS
    sol_px = pricer.sol_usd()
    holdings = []
    for ta in token_accts:
        info = ((ta.get("account") or {}).get("data") or {}).get("parsed", {}).get("info", {})
        amt = float((info.get("tokenAmount") or {}).get("uiAmountString") or 0)
        if amt <= 0:
            continue
        mint = info["mint"]
        px = pricer.usd(mint)
        holdings.append({"mint": mint, "name": token_name(mint), "amount": amt, "price": px,
                         "liq": getattr(pricer, "liq", {}).get(mint),
                         "usd": amt * px if px else None})
    agg = {}
    for h in holdings:
        a = agg.setdefault(h["mint"], dict(h, amount=0.0, usd=None if h["usd"] is None else 0.0))
        a["amount"] += h["amount"]
        if h["usd"] is not None:
            a["usd"] = (a["usd"] or 0) + h["usd"]
    holdings = sorted(agg.values(), key=lambda h: (h["usd"] is None, -(h["usd"] or 0), -h["amount"]))
    priced_total = sum(h["usd"] for h in holdings if h["usd"] is not None) + (sol * sol_px if sol_px else 0)

    parsed = sorted([p for p in parsed if p], key=lambda p: p["time"] or 0)
    complete = len(sigs) < requested_limit
    times = [p["time"] for p in parsed if p["time"]]
    days = {dt.datetime.fromtimestamp(t, dt.timezone.utc).date().isoformat() for t in times}
    prog_count = defaultdict(int)
    for p in parsed:
        for pr in p["programs"]:
            if pr not in (SYSTEM_PROGRAM, "ComputeBudget111111111111111111111111111111"):
                prog_count[pr] += 1
    activity = {
        "signatures_seen": len(sigs), "txs_analysed": len(parsed),
        "failed": sum(1 for p in parsed if not p["ok"]),
        "first_time": min(times) if times else None, "last_time": max(times) if times else None,
        "active_days": len(days), "history_complete": complete,
        "fees_paid_sol": sum(p["fee_sol"] for p in parsed),
        "top_programs": [(PROGRAM_NAMES.get(k, k[:4] + ".." + k[-4:]), k, v)
                         for k, v in sorted(prog_count.items(), key=lambda kv: -kv[1])[:8]],
    }
    # large movements
    moves = []
    for p in parsed:
        if not p["ok"]:
            continue
        for c in p["cps"]:
            px = pricer.usd(c["mint"])
            usd = c["amount"] * px if px else None
            big = (usd is not None and usd >= 1000) or (usd is None and c["mint"] == WSOL and c["amount"] >= 10)
            if big:
                moves.append({**c, "usd": usd, "time": p["time"], "sig": p["sig"]})
    moves.sort(key=lambda m: -(m["usd"] or m["amount"]))
    # counterparties
    cp = defaultdict(lambda: {"txs": 0, "usd": 0.0, "sol": 0.0, "in": 0, "out": 0})
    for p in parsed:
        if not p["ok"]:
            continue
        for c in p["cps"]:
            e = cp[c["cp"]]
            e["txs"] += 1
            e[c["dir"]] += 1
            px = pricer.usd(c["mint"])
            if px:
                e["usd"] += c["amount"] * px
            if c["mint"] == WSOL:
                e["sol"] += c["amount"]
    cps = sorted(([a, v] for a, v in cp.items()), key=lambda kv: (-kv[1]["txs"], -kv[1]["usd"]))[:10]
    # flows
    sol_in = sum(p["sol_delta"] for p in parsed if p["ok"] and p["sol_delta"] > 0)
    sol_out = -sum(p["sol_delta"] for p in parsed if p["ok"] and p["sol_delta"] < 0)
    pnl = realized_pnl(parsed)
    acct_owner = (acct or {}).get("owner")
    exec_ = bool((acct or {}).get("executable"))
    kind = ("account not found on chain (never funded)" if acct is None else
            "program (executable)" if exec_ else
            "plain system wallet" if acct_owner == SYSTEM_PROGRAM else
            f"program-owned account (owner {acct_owner[:6]}..): may not be a user wallet")
    return {"wallet": wallet, "kind": kind, "sol": sol, "sol_usd": sol * sol_px if sol_px else None,
            "sol_price": sol_px, "holdings": holdings, "priced_total": priced_total,
            "activity": activity, "moves": moves[:15], "counterparties": cps,
            "flows": {"sol_in": sol_in, "sol_out": sol_out, "net": sol_in - sol_out},
            "pnl": pnl, "price_notes": pricer.notes(), "price_mode": pricer.mode}


def build_wallet_report(wallet, rpc=None, pricer=None, tx_limit=60, sig_limit=100, now=None):
    if not is_pubkey(wallet):
        raise ValueError("not a valid Solana address (base58, 32 bytes)")
    rpc = rpc or Rpc()
    pricer = pricer or Pricer(rpc)
    acct = rpc.account(wallet)
    bal = rpc.call("getBalance", [wallet])
    sol_lamports = (bal or {}).get("value", 0) if isinstance(bal, dict) else 0
    tas = rpc.token_accounts_by_owner(wallet, TOKEN_PROGRAM) + rpc.token_accounts_by_owner(wallet, TOKEN_2022_PROGRAM)
    sigs = rpc.signatures(wallet, limit=sig_limit)
    parsed = []
    for s in sigs[:tx_limit]:
        parsed.append(parse_tx(rpc.transaction(s["signature"]), wallet))
    rep = analyze(wallet, acct, sol_lamports, tas, sigs, parsed, pricer, sig_limit)
    rep["tx_limit"], rep["sig_limit"] = tx_limit, sig_limit
    rep["rpc_label"] = rpc.label
    rep["generated"] = (now or dt.datetime.now(dt.timezone.utc)).strftime("%Y-%m-%d %H:%M UTC")
    rep["rpc_calls"] = rpc.calls
    return rep
