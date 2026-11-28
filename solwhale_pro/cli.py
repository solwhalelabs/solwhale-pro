"""CLI: python -m solwhale_pro wallet <ADDR> | token <MINT> [--out DIR]"""
import argparse, json, os, sys

from .render import render
from .rpc import Rpc, RpcError, is_pubkey
from .token import build_token_report
from .wallet import build_wallet_report


def generate(kind, target, out_dir=None, rpc=None, **kw):
    """Build + render + optionally write. Returns {'md','html','paths','summary'}."""
    if not is_pubkey(target):
        raise ValueError("invalid Solana address")
    rep = build_wallet_report(target, rpc=rpc, **kw) if kind == "wallet" else build_token_report(target, rpc=rpc, **kw)
    md, html_ = render(kind, rep)
    paths = {}
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)
        for ext, body in (("md", md), ("html", html_)):
            p = os.path.join(out_dir, f"{kind}-{target[:8]}.{ext}")
            with open(p, "w") as f:
                f.write(body)
            paths[ext] = p
    return {"md": md, "html": html_, "paths": paths, "report": rep}


def main(argv=None):
    ap = argparse.ArgumentParser(prog="solwhale_pro")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for k in ("wallet", "token"):
        p = sub.add_parser(k)
        p.add_argument("target")
        p.add_argument("--out", default="reports")
    f = sub.add_parser("fulfil", help="fulfil a verified report or access order")
    f.add_argument("--order-id", required=True)
    f.add_argument("--product", required=True, choices=["wallet_report", "token_report", "alerts_30d", "bundle_5"])
    f.add_argument("--target", default="")
    f.add_argument("--email", default="")
    f.add_argument("--webhook", default="", help="disabled at launch (RSS and webhook coming soon)")
    f.add_argument("--out", default="orders")
    f.add_argument("--state", default="state")
    ac = sub.add_parser("activate", help="activate a paid alerts/credits order by order ID + email")
    ac.add_argument("--order-id", required=True)
    ac.add_argument("--email", required=True)
    ac.add_argument("--webhook", default="", help="disabled at launch (RSS and webhook coming soon)")
    ac.add_argument("--min-usd", type=float, default=None)
    ac.add_argument("--state", default="state")
    al = sub.add_parser("alerts", help="poll sampled whale moves; write daily email digests (RSS and webhooks coming soon)")
    al.add_argument("--watch-once", action="store_true")
    al.add_argument("--deliver", action="store_true", help="after a poll, write daily email digest files")
    al.add_argument("--min-usd", type=float, default=50000)
    al.add_argument("--max-slots", type=int, default=8)
    al.add_argument("--state", default="state")
    al.add_argument("--feeds", default="feeds")
    al.add_argument("--digests", default="digests")
    al.add_argument("--send-webhooks", action="store_true", help="disabled at launch (signed webhook coming soon)")
    a = ap.parse_args(argv)
    try:
        if a.cmd in ("wallet", "token"):
            res = generate(a.cmd, a.target, a.out)
            print("wrote", ", ".join(res["paths"].values()))
        elif a.cmd == "fulfil":
            from .config import rss_and_webhooks_enabled
            from .fulfil import fulfil_order
            rss_on = rss_and_webhooks_enabled()
            if a.webhook and not rss_on:
                raise ValueError("private RSS and signed webhook are coming soon; "
                                 "--webhook is not accepted at launch")
            r = fulfil_order({"order_id": a.order_id, "product": a.product, "target": a.target,
                              "email": a.email, "webhook_url": (a.webhook or None) if rss_on else None},
                             a.out, state_dir=a.state)
            print(json.dumps({k: v for k, v in r.items() if k != "webhook_secret" or v}, default=str))
            return 0 if r["status"] == "ok" else 2
        elif a.cmd == "activate":
            from .config import rss_and_webhooks_enabled
            from .store import Store
            rss_on = rss_and_webhooks_enabled()
            if a.webhook and not rss_on:
                raise ValueError("private RSS and signed webhook are coming soon; "
                                 "--webhook is not accepted at launch")
            ok, res = Store(a.state).activate(a.order_id, a.email,
                                              webhook_url=(a.webhook or None) if rss_on else None,
                                              min_usd=a.min_usd)
            print(json.dumps({"ok": ok, **res}, default=str))
            return 0 if ok else 2
        elif a.cmd == "alerts":
            from .alerts import Watcher, format_alert
            from .config import rss_and_webhooks_enabled
            from .deliver import deliver_events, WebhookSender
            from .store import Store
            rss_on = rss_and_webhooks_enabled()
            if a.send_webhooks and not rss_on:
                raise ValueError("--send-webhooks is disabled on the sold launch path "
                                 "(private RSS and signed webhook are coming soon)")
            ev = Watcher(state_path=os.path.join(a.state, "watch.json"), max_slots=a.max_slots).poll(a.min_usd) if (a.watch_once or a.deliver) else []
            for e in ev:
                print(format_alert(e) + "\n" + "-" * 40)
            if a.deliver:
                sender = WebhookSender(dry_run=not a.send_webhooks) if rss_on else None
                deliver_events(ev, Store(a.state), feeds_dir=a.feeds, digest_dir=a.digests,
                               webhook_sender=sender)
            elif not a.watch_once:
                print("use --watch-once and/or --deliver")
    except (ValueError, RpcError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
