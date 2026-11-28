"""Order fulfilment for the payment verifier (Dev Builder).

fulfil_order and activate require a paid record that the verifier confirmed:
reference or memo match, plus the on-chain transaction signature paying the
allowlisted Sales address. The file paid_orders.json is never trusted on its own.
Reports and access codes are delivered only to the email captured at order time.
The free `wallet` / `token` CLI remains an unpaid, operator-only sample path.
"""
import json, os

from .cli import generate
from .payment import require_verified_payment
from .rpc import RpcError, is_pubkey
from .store import ORDER_RE, PRODUCTS, Store

REPORT_PRODUCTS = {"wallet_report": "wallet", "token_report": "token"}
ACCESS_PRODUCTS = {"alerts_30d", "bundle_5"}


def fulfil_order(order, out_root="orders", rpc=None, state_dir="state", confirm=None):
    oid, prod = order.get("order_id", ""), order.get("product", "")
    if not ORDER_RE.match(oid):
        return {"status": "error", "order_id": oid, "files": {}, "error": "invalid order_id"}
    if prod not in PRODUCTS:
        return {"status": "error", "order_id": oid, "files": {}, "error": "unknown product"}
    rec, err = require_verified_payment(
        oid, order.get("email"), product=prod, state_dir=state_dir, rpc=rpc,
        confirm=confirm, target=order.get("target"))
    if err:
        return {"status": "error", "order_id": oid, "files": {}, "error": err}
    if prod in REPORT_PRODUCTS:
        return _fulfil_report(order, out_root, rpc)
    return _fulfil_access(order, state_dir, confirm=confirm, rpc=rpc)


def _fulfil_report(order, out_root, rpc):
    oid, prod, target = order["order_id"], order["product"], order.get("target", "")
    # Files stay under the order id for the operator; they must not be served at a
    # public /orders/<order_id>/ URL (the memo is on-chain). Email them to the buyer.
    d = os.path.join(out_root, oid)
    rp = os.path.join(d, "result.json")
    if os.path.exists(rp):
        with open(rp) as f:
            return json.load(f)
    if not is_pubkey(target):
        return {"status": "error", "order_id": oid, "files": {}, "error": "invalid target address"}
    try:
        res = generate(REPORT_PRODUCTS[prod], target, d, rpc=rpc)
        out = {"status": "ok", "order_id": oid, "files": res["paths"], "error": None,
               "generated": res["report"]["generated"], "email": (order.get("email") or "").strip().lower()}
    except (RpcError, ValueError) as e:
        return {"status": "error", "order_id": oid, "files": {}, "error": str(e)}
    os.makedirs(d, exist_ok=True)
    with open(rp, "w") as f:
        json.dump(out, f)
    return out


def _fulfil_access(order, state_dir, confirm=None, rpc=None):
    from .config import rss_and_webhooks_enabled
    rss_on = rss_and_webhooks_enabled()
    if order.get("webhook_url") and not rss_on:
        return {"status": "error", "order_id": order["order_id"], "files": {},
                "error": "private RSS and signed webhook are coming soon; "
                         "webhook_url is not accepted at launch"}
    store = Store(state_dir)
    ok, res = store.activate(order["order_id"], order.get("email"),
                             webhook_url=order.get("webhook_url") if rss_on else None,
                             min_usd=order.get("min_usd"),
                             confirm=confirm, rpc=rpc)
    if not ok:
        return {"status": "error", "order_id": order["order_id"], "files": {}, "error": res.get("error")}
    out = {"status": "ok", "order_id": order["order_id"], "files": {}, "error": None,
           "activation": res.get("status")}
    skip = {"status"}
    if not rss_on:
        skip.update({"feed_token", "webhook_secret", "webhook_url"})
    for k, v in res.items():
        if k not in skip:
            out[k] = v
    return out
