"""Render report dicts to Markdown + self-contained HTML (no external assets, all text HTML-escaped)."""
import datetime as dt
import html

from .labels import addr_name, short, token_name

DISCLAIMER = ("Informational analysis of public blockchain data. Not financial, investment, legal or tax advice. "
              "No profit is promised or implied, and nothing here says any token or wallet is safe. Data may be "
              "incomplete or wrong; verify independently before acting.")


def L(text, url):
    return ("link", str(text), url)


def acct(a):
    return L(addr_name(a), f"https://solscan.io/account/{a}")


def txl(sig):
    return L(sig[:8] + "..", f"https://solscan.io/tx/{sig}")


def ts(t):
    return dt.datetime.fromtimestamp(t, dt.timezone.utc).strftime("%Y-%m-%d %H:%M") if t else "n/a"


def usd(v, d=0):
    return "n/a" if v is None else f"${v:,.{d}f}"


def num(v):
    v = float(v)
    return f"{v:,.2f}" if abs(v) >= 1 else f"{v:,.6g}"


# ---------------------------------------------------------------- renderers
def _cell_md(c):
    if isinstance(c, tuple):
        return f"[{c[1].replace('|', '/')}]({c[2]})"
    return str(c).replace("|", "/").replace("\n", " ")


def _cell_html(c):
    if isinstance(c, tuple):
        return f'<a href="{html.escape(c[2], quote=True)}" rel="noopener">{html.escape(c[1])}</a>'
    return html.escape(str(c))


def to_markdown(doc):
    out = []
    for b in doc:
        k = b[0]
        if k == "h1":
            out += [f"# {b[1]}", ""]
        elif k == "h2":
            out += [f"## {b[1]}", ""]
        elif k == "p":
            out += [b[1], ""]
        elif k == "note":
            out += [f"> {b[1]}", ""]
        elif k == "ul":
            out += [f"- {_cell_md(i)}" for i in b[1]] + [""]
        elif k == "table":
            if not b[2]:
                out += ["_none found in the analysed window_", ""]
                continue
            out += ["| " + " | ".join(b[1]) + " |", "|" + "---|" * len(b[1])]
            out += ["| " + " | ".join(_cell_md(c) for c in r) + " |" for r in b[2]] + [""]
        elif k == "flags":
            for f in b[1]:
                out.append(f"- **{f['level']}** `{f['code']}`: {f['text']}")
            out.append("")
    return "\n".join(out)


CSS = ("body{font:15px/1.5 system-ui,sans-serif;max-width:960px;margin:2em auto;padding:0 1em;color:#1b1b1f}"
       "h1{font-size:1.6em}h2{margin-top:1.6em;border-bottom:1px solid #ddd;padding-bottom:.2em}"
       "table{border-collapse:collapse;width:100%;font-size:13px}td,th{border-bottom:1px solid #e3e3e8;padding:4px 8px;text-align:left}"
       "th{background:#f4f4f8}blockquote{margin:1em 0;padding:.6em 1em;background:#fff8e1;border-left:4px solid #f0b400}"
       ".f{padding:.4em .8em;margin:.3em 0;border-left:5px solid #999;background:#f7f7f9}.HIGH{border-color:#d32f2f}"
       ".MED{border-color:#f57c00}.INFO{border-color:#1976d2}.LOW{border-color:#fbc02d}code{background:#eee;padding:0 3px}")


def to_html(doc, title):
    out = [f"<!doctype html><html lang=en><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'>"
           f"<title>{html.escape(title)}</title><style>{CSS}</style><body>"]
    for b in doc:
        k = b[0]
        if k in ("h1", "h2"):
            out.append(f"<{k}>{html.escape(b[1])}</{k}>")
        elif k == "p":
            out.append(f"<p>{html.escape(b[1])}</p>")
        elif k == "note":
            out.append(f"<blockquote>{html.escape(b[1])}</blockquote>")
        elif k == "ul":
            out.append("<ul>" + "".join(f"<li>{_cell_html(i)}</li>" for i in b[1]) + "</ul>")
        elif k == "table":
            if not b[2]:
                out.append("<p><em>none found in the analysed window</em></p>")
                continue
            out.append("<table><tr>" + "".join(f"<th>{html.escape(h)}</th>" for h in b[1]) + "</tr>")
            out += ["<tr>" + "".join(f"<td>{_cell_html(c)}</td>" for c in r) + "</tr>" for r in b[2]]
            out.append("</table>")
        elif k == "flags":
            for f in b[1]:
                out.append(f"<div class='f {html.escape(f['level'])}'><b>{html.escape(f['level'])}</b> "
                           f"<code>{html.escape(f['code'])}</code> {html.escape(f['text'])}</div>")
    out.append("</body></html>")
    return "".join(out)


# ---------------------------------------------------------------- wallet doc
def wallet_doc(r):
    a = r["activity"]
    d = [("h1", f"Wallet intelligence report: {short(r['wallet'], 6)}"),
         ("p", f"Address: {r['wallet']}  |  Generated: {r['generated']}  |  Data: {r['rpc_label']}"),
         ("note", DISCLAIMER),
         ("h2", "1. Overview"),
         ("ul", [f"Account type: {r['kind']}",
                 f"SOL balance: {r['sol']:,.4f} SOL ({usd(r['sol_usd'], 2)})",
                 f"Token holdings: {len(r['holdings'])} non-zero tokens",
                 f"Priced portfolio (SOL + priced tokens): {usd(r['priced_total'], 2)} (unpriced tokens excluded)"]),
         ("h2", "2. Activity"),
         ("ul", [f"Signatures seen: {a['signatures_seen']} (analysed in detail: {a['txs_analysed']}). "
                 + ("This is the wallet's complete history." if a["history_complete"]
                    else f"This is only the most recent {r['sig_limit']} signatures, not the full history."),
                 f"Window: {ts(a['first_time'])} to {ts(a['last_time'])} UTC; active on {a['active_days']} distinct day(s)",
                 f"Failed transactions: {a['failed']}  |  Fees paid by this wallet in window: {a['fees_paid_sol']:.5f} SOL"]),
         ("table", ["Program", "Txs in window"], [[L(n, f"https://solscan.io/account/{k}"), c] for n, k, c in a["top_programs"]]),
         ("h2", "3. Top tokens held"),
         ("table", ["Token", "Mint", "Amount", "Price", "Value (USD)", "% of priced"],
          [[h["name"], L(short(h["mint"], 5), f"https://solscan.io/token/{h['mint']}"), num(h["amount"]),
            (usd(h["price"], 6) if h["price"] and h["price"] < 1 else usd(h["price"], 2))
            + (f" (THIN POOL ${h['liq']:,.0f}: mark unreliable)" if h.get("liq") and h["liq"] < 100_000 else ""),
            usd(h["usd"], 2), ("n/a" if h["usd"] is None or not r["priced_total"] else f"{100 * h['usd'] / r['priced_total']:.1f}%")]
           for h in r["holdings"][:15]]),
         ("h2", "4. Large movements in the analysed window"),
         ("p", "Movements worth >= $1,000 (or >= 10 SOL when SOL cannot be priced). Counterparty = the account on the opposite side."),
         ("table", ["Time (UTC)", "Direction", "Asset", "Amount", "USD", "Counterparty", "Tx"],
          [[ts(m["time"]), m["dir"], m["asset"], num(m["amount"]), usd(m["usd"]), acct(m["cp"]), txl(m["sig"])]
           for m in r["moves"]]),
         ("h2", "5. Top counterparties"),
         ("table", ["Counterparty", "Txs", "In / Out", "SOL moved", "USD moved (priced)"],
          [[acct(x), v["txs"], f"{v['in']} / {v['out']}", f"{v['sol']:,.3f}", usd(v["usd"])] for x, v in r["counterparties"]]),
         ("p", "Counterparties are often DEX pools, routers or exchange wallets; an address appearing here is not evidence of any relationship.")]
    f, pnl = r["flows"], r["pnl"]
    d += [("h2", "6. Flows and PnL (where data allows)"),
          ("ul", [f"SOL received in window: {f['sol_in']:,.3f}  |  SOL sent: {f['sol_out']:,.3f}  |  net: {f['net']:+,.3f} SOL (excludes fees; includes swaps, so this is NOT profit)"])]
    pos = pnl["positions"]
    rows = [[token_name(m), L(short(m, 5), f"https://solscan.io/token/{m}"), p["trades"], num(p["bought_qty"]),
             usd(p["bought_usd"], 2), num(p["sold_qty"]), usd(p["sold_usd"], 2), usd(p["realized"], 2),
             (num(p["unmatched_sold_qty"]) if p["unmatched_sold_qty"] else "-")] for m, p in pos.items()]
    d += [("p", "Realized PnL is computed ONLY for swaps of a single token against USDC/USDT/PYUSD inside the analysed window, "
                "using average cost and a 1.00 USD stable peg. Swaps against SOL, multi-token swaps, airdrops and transfers are not valued"
                f" ({pnl['skipped_swaps']} swap-like transaction(s) skipped). Tokens bought before the window have no cost basis (shown as unmatched sold qty), so realized PnL can be incomplete."),
          ("table", ["Token", "Mint", "Trades", "Bought qty", "Spent USD", "Sold qty", "Received USD", "Realized PnL USD", "Unmatched sold qty"], rows),
          ("p", "Unrealized PnL and full-history PnL are not computed (they need historical prices and complete history).")]
    d += [("h2", "7. Data sources and limits"),
          ("ul", ["Solana RPC (accounts, balances, parsed transactions).", *r["price_notes"],
                  f"Analysed at most {r['tx_limit']} most-recent transactions out of {r['sig_limit']} signatures requested.",
                  "Labels are minimal and best-effort; most addresses are unlabelled.",
                  "Heuristics: counterparty = largest opposite-sign balance change, which can be a pool vault or fee account.",
                  "Not checked: wallet ownership/identity, off-chain activity, other chains, NFTs, staking/DeFi positions, closed token accounts."]),
          ("note", DISCLAIMER)]
    return d


# ---------------------------------------------------------------- token doc
def token_doc(r):
    mi, dx, cc = r["info"], r.get("dex"), r["conc"]
    name = r.get("name") or token_name(r["mint"])
    sym = r.get("symbol") or ""
    src = r["rpc_label"]
    if r.get("fixture_note"):
        src += " (synthetic fixture, no network)"
    d = [("h1", f"Token due-diligence report: {name} {('(' + sym + ')') if sym else ''}".strip()),
         ("p", f"Mint: {r['mint']}  |  Generated: {r['generated']}  |  Data: {src}")]
    if r.get("operator_only"):
        d.append(("note", "OPERATOR-ONLY: contains data from a source without commercial rights. Do NOT sell or publish."))
    d += [("note", "This is a list of risk flags from public data, NOT a safety rating. A token with no flags can still be a scam; "
                   "a token with flags may still be legitimate. Section 7 lists what was not checked. " + DISCLAIMER),
          ("h2", "1. Risk flags")]
    d.append(("flags", r["flags"]))
    if mi and mi.get("is_mint"):
        sup = mi["supply"] / 10 ** (mi["decimals"] or 0)
        d += [("h2", "2. Mint facts (on-chain)"),
              ("ul", [f"Token program: {mi['program']}  |  Decimals: {mi['decimals']}  |  Supply: {sup:,.2f}",
                      f"Mint authority: {'renounced (none)' if not mi['mint_authority'] else mi['mint_authority']}",
                      f"Freeze authority: {'none' if not mi['freeze_authority'] else mi['freeze_authority']}",
                      f"Token-2022 extensions: {', '.join(mi['extensions']) if mi['extensions'] else 'none'}"]),
              ("h2", "3. Holder concentration (top 20 token accounts)")]
        if cc:
            d += [("ul", [f"Top 1 / 5 / 10 holders (all): {cc['top1']:.1f}% / {cc['top5']:.1f}% / {cc['top10']:.1f}% of supply",
                          f"Excluding program/PDA-controlled accounts (pools, vaults, burn): {cc['w_top1']:.1f}% / {cc['w_top5']:.1f}% / {cc['w_top10']:.1f}%"]),
                  ("table", ["#", "Owner", "Type", "% of supply"],
                   [[i + 1, acct(x["owner"]), x.get("label") or ("program/PDA-controlled" if x["pc"] else "wallet"), f"{x['pct']:.2f}%"]
                    for i, x in enumerate(cc["rows"][:15])]),
                  ("p", "Owners are grouped from the 20 largest token accounts only. 'wallet' only means a normal keypair address: it may be an exchange, custodian, market maker or team wallet. 'PDA-controlled' is inferred (address is off the ed25519 curve or owned by a program) and usually means a pool/vault, but can also be a team vesting/treasury program.")]
        else:
            d.append(("p", "Holder data unavailable on this RPC."))
    mkt = r.get("market")
    d.append(("h2", "4. Liquidity and market (on-chain pool reserves)"))
    if mkt is None:
        d.append(("p", "On-chain pool reserves could not be fetched from this RPC."))
    elif mkt.get("pools", 0) == 0:
        d.append(("p", "No Raydium AMM v4 pool versus SOL or a USD stablecoin was found. Pools on other AMMs are not scanned."))
    else:
        programs = ", ".join(mkt.get("programs") or [mkt.get("top_program") or "Raydium AMM v4"])
        price = mkt.get("price")
        price_s = f"{price:.6g}" if isinstance(price, (int, float)) else "n/a"
        d += [("ul", [f"Priced pools found: {mkt['pools']} on {programs}",
                      f"Total liquidity (both sides of reserves): {usd(mkt['total_liq'])}; "
                      f"deepest pool: {usd(mkt['top_liq'])} on {mkt.get('top_program')} vs {mkt.get('quote')}",
                      f"Spot price: {price_s} USD  |  Fully diluted value (supply × spot): {usd(mkt.get('fdv'))}"]),
              ("p", "Price and liquidity are spot marks from on-chain pool reserves at generation time, using the "
                    "on-chain SOL/USD rate (or a $1 stablecoin peg) for the quote side. Thin or spoofed pools can "
                    "badly mis-price a token. 24-hour volume, buys/sells and price change are not computed.")]
    age, ad = r.get("age") or {}, r.get("age_days")
    d.append(("h2", "5. Age"))
    ul = []
    if age.get("first_seen") and age.get("exact"):
        ul.append(f"Earliest on-chain activity for the mint: {ts(age['first_seen'])} UTC (complete history seen); about {ad:.1f} days ago")
    elif age.get("first_seen"):
        ul.append("The mint has more than 3,000 transactions, so its creation date was not determined from chain data "
                  "(it is older than the oldest of the 3,000 most recent transactions scanned).")
    if dx and dx.get("oldest_pair_ms"):
        ul.append(f"Oldest DEX pair created: {dt.datetime.fromtimestamp(dx['oldest_pair_ms'] / 1000, dt.timezone.utc):%Y-%m-%d %H:%M} UTC")
    d.append(("ul", ul or ["Age could not be determined."]))
    d += [("h2", "6. Large moves by top holders"),
          ("p", "Transfers of >= 0.1% of supply among the last 8 transactions on the token accounts of the five largest non-program holders (older activity not scanned)."),
          ("table", ["Time (UTC)", "Holder", "Change (tokens)", "% of supply", "Tx"],
           [[ts(m["time"]), acct(m["holder"]), f"{m['delta']:+,.2f}", f"{m['pct']:.2f}%", txl(m["sig"])] for m in r["moves"]]),
          ("h2", "7. What was NOT checked"), ("ul", r["not_checked"]),
          ("h2", "8. Sources"), ("ul", r["sources"]), ("note", DISCLAIMER)]
    return d


def render(kind, r):
    doc = wallet_doc(r) if kind == "wallet" else token_doc(r)
    title = doc[0][1]
    return to_markdown(doc), to_html(doc, title)


# ---------------------------------------------------------------- chat summaries (plain text, <4000 chars)
def summary_wallet(r):
    a = r["activity"]
    lines = [f"Wallet {short(r['wallet'], 6)} ({r['kind']})",
             f"SOL {r['sol']:,.4f} ({usd(r['sol_usd'], 2)}); {len(r['holdings'])} token holdings",
             f"Activity: {a['txs_analysed']} txs analysed, {a['failed']} failed, {a['active_days']} active day(s), "
             f"{ts(a['first_time'])} to {ts(a['last_time'])} UTC" + ("" if a["history_complete"] else " (recent only)"),
             f"Large movements (>= $1k): {len(r['moves'])}"]
    for m in r["moves"][:3]:
        lines.append(f"  {m['dir']} {num(m['amount'])} {m['asset']} ({usd(m['usd'])}) vs {addr_name(m['cp'])}")
    if r["counterparties"]:
        lines.append("Top counterparties: " + ", ".join(f"{addr_name(x)} ({v['txs']})" for x, v in r["counterparties"][:3]))
    n = sum(1 for p in r["pnl"]["positions"].values() if p["trades"])
    lines.append(f"Realized PnL (USDC/USDT-paired swaps only): {n} token(s) with matched trades; see attached report.")
    lines.append("Full report attached (HTML + Markdown). Not financial advice; data may be incomplete.")
    return "\n".join(lines)


def summary_token(r):
    mi, cc = r["info"], r["conc"]
    nm = r.get("symbol") or token_name(r["mint"])
    lines = [f"Token {nm} {short(r['mint'], 6)}"]
    if mi and mi.get("is_mint"):
        lines.append(f"Mint authority: {'renounced' if not mi['mint_authority'] else 'ACTIVE'}; "
                     f"freeze authority: {'none' if not mi['freeze_authority'] else 'SET'}")
    if cc:
        lines.append(f"Top10 non-program holders: {cc['w_top10']:.1f}% of supply (top1 {cc['w_top1']:.1f}%)")
    mkt = r.get("market")
    if mkt and mkt.get("pools"):
        lines.append(f"Liquidity (on-chain pool reserves): {usd(mkt['total_liq'])} across {mkt['pools']} priced pool(s)")
    elif mkt is not None and mkt.get("pools", 0) == 0:
        lines.append("No priced on-chain pool found (Raydium AMM v4 vs SOL or a USD stablecoin).")
    else:
        lines.append("On-chain pool reserves could not be fetched.")
    lines.append("Flags:")
    lines += [f"  [{f['level']}] {f['text']}" for f in r["flags"] if f["level"] != "INFO"] or ["  (no HIGH/MED/LOW flags raised)"]
    lines.append("This is a list of risk flags, NOT a safety rating. See the attached report for what was not checked.")
    return "\n".join(lines)
