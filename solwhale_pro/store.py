"""JSON-file store for subscriptions, report credits and redeemed orders (atomic writes).

Activation is by order ID and email. At launch, activate does not
accept a webhook URL and does not issue feed tokens or webhook secrets (private RSS
and signed webhooks are coming soon). Those fields may exist on older records and
must never be logged or committed.
"""
import json, os, re, secrets, tempfile, time

ORDER_RE = re.compile(r"^SWP-[A-Z0-9]{6,16}$")
PRODUCTS = {"wallet_report": {"credits": 1}, "token_report": {"credits": 1}, "alerts_30d": {"days": 30},
            "bundle_5": {"credits": 5}}
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _load(path):
    try:
        with open(path) as f:
            return json.load(f)
    except (FileNotFoundError, ValueError):
        return {}


def _save(path, data):
    d = os.path.dirname(os.path.abspath(path))
    os.makedirs(d, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=d)
    with os.fdopen(fd, "w") as f:
        json.dump(data, f, indent=1, sort_keys=True)
    os.replace(tmp, path)


def _blank():
    return {"alerts_until": 0, "min_usd": 50000, "credits": 0, "redeemed": [],
            "email": None, "webhook_url": None, "webhook_secret": None, "feed_token": None}


class Store:
    """state_dir/subs.json : subscriber_id -> record
       state_dir/paid_orders.json : written by the payment verifier (Dev Builder); read here:
            {order_id: {"product", "status": "paid", "tx", "amount", "asset"}}"""

    def __init__(self, state_dir="state"):
        self.dir = state_dir
        self.subs_path = os.path.join(state_dir, "subs.json")
        self.paid_path = os.path.join(state_dir, "paid_orders.json")

    def get(self, sid):
        rec = _load(self.subs_path).get(str(sid), _blank())
        for k, v in _blank().items():
            rec.setdefault(k, v)
        return rec

    def put(self, sid, rec):
        d = _load(self.subs_path)
        d[str(sid)] = rec
        _save(self.subs_path, d)

    def find_by_email(self, email):
        email = (email or "").strip().lower()
        for sid, rec in _load(self.subs_path).items():
            if (rec.get("email") or "").strip().lower() == email:
                return sid, rec
        return None, None

    def paid_order(self, order_id):
        """Raw paid row (status/product only). Fulfilment must use payment.require_verified_payment."""
        o = _load(self.paid_path).get(order_id)
        return o if o and o.get("status") == "paid" and o.get("product") in PRODUCTS else None

    def already_redeemed(self, order_id):
        for sid, rec in _load(self.subs_path).items():
            if order_id in rec.get("redeemed", []):
                return sid
        return None

    def activate(self, order_id, email, webhook_url=None, min_usd=None, now=None, subscriber_id=None,
                 confirm=None, rpc=None):
        """Activate a paid order by order ID + the delivery email captured at order time.

        Requires a verifier-confirmed payment (reference or memo, plus the on-chain tx
        to the Sales address). Anyone who only knows the public order ID is refused.
        result on success includes subscriber_id, credits, alerts_until. At launch,
        feed_token and webhook_secret are not issued or returned.
        """
        from .config import rss_and_webhooks_enabled
        from .payment import require_verified_payment
        now = now or time.time()
        email = (email or "").strip().lower()
        rss_on = rss_and_webhooks_enabled()
        if webhook_url and not rss_on:
            return False, {"error": "private RSS and signed webhook are coming soon; "
                           "webhook_url is not accepted at launch"}
        if not ORDER_RE.match(order_id or ""):
            return False, {"error": "invalid order_id (format SWP-XXXXXXXX)"}
        if not EMAIL_RE.match(email):
            return False, {"error": "a valid email is required to activate"}
        o, err = require_verified_payment(order_id, email, state_dir=self.dir, rpc=rpc, confirm=confirm)
        if err:
            return False, {"error": err}
        existing = self.already_redeemed(order_id)
        if existing:
            rec = self.get(existing)
            if (rec.get("email") or "").strip().lower() != email:
                return False, {"error": "email does not match the email captured at order time"}
            out = {"status": "already_activated", "subscriber_id": existing, "product": o["product"],
                   "credits": rec.get("credits", 0), "alerts_until": rec.get("alerts_until", 0),
                   "feed_token": None, "webhook_secret": None, "email": rec.get("email")}
            if rss_on:
                out["feed_token"] = rec.get("feed_token")
            return True, out
        sid = subscriber_id or self.find_by_email(email)[0] or ("sub_" + secrets.token_hex(8))
        rec = self.get(sid)
        rec["email"] = email
        p = PRODUCTS[o["product"]]
        if "days" in p:
            rec["alerts_until"] = max(rec.get("alerts_until") or 0, now) + p["days"] * 86400
            if rss_on and not rec.get("feed_token"):
                rec["feed_token"] = secrets.token_urlsafe(24)
        if "credits" in p:
            rec["credits"] = rec.get("credits", 0) + p["credits"]
        if min_usd:
            rec["min_usd"] = float(min_usd)
        secret_out = None
        if rss_on and webhook_url:
            rec["webhook_url"] = webhook_url
            if not rec.get("webhook_secret"):
                rec["webhook_secret"] = secrets.token_urlsafe(32)
                secret_out = rec["webhook_secret"]
        rec.setdefault("redeemed", []).append(order_id)
        self.put(sid, rec)
        return True, {"status": "activated", "subscriber_id": sid, "product": o["product"],
                      "credits": rec.get("credits", 0), "alerts_until": rec.get("alerts_until", 0),
                      "feed_token": rec.get("feed_token") if rss_on else None,
                      "webhook_secret": secret_out if rss_on else None,
                      "email": email}

    def use_credit(self, sid):
        rec = self.get(sid)
        if rec.get("credits", 0) <= 0:
            return False
        rec["credits"] -= 1
        self.put(sid, rec)
        return True

    def alert_subscribers(self, now=None):
        now = now or time.time()
        return [(sid, rec) for sid, rec in _load(self.subs_path).items() if rec.get("alerts_until", 0) > now]

    def set_min_usd(self, sid, v):
        rec = self.get(sid)
        rec["min_usd"] = v
        self.put(sid, rec)
