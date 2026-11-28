"""Alert delivery: email digest, RSS feeds, and signed webhooks.

Webhooks and email are dry-run by default (print / write files, no network).
Webhook secrets and feed tokens are never logged.

The default digest is daily: the operator (Analytics Builder) runs --deliver once a day
and sends the written .eml from the team inbox by hand. There is no automated SMTP.
"""
import hashlib, hmac, json, os, re, time, urllib.error, urllib.parse, urllib.request
from datetime import datetime, timezone
from xml.sax.saxutils import escape as xml_esc

from .alerts import format_alert
from .labels import short

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
# Public teaser: hide exact USD and full addresses; paid feeds include them.
TEASER_MAX = 20
PAID_MAX = 50


def valid_email(s):
    return bool(isinstance(s, str) and EMAIL_RE.match(s) and len(s) <= 200)


def valid_webhook_url(s, allow_http_localhost=True):
    if not isinstance(s, str) or len(s) > 500:
        return False
    if s.startswith("https://"):
        return True
    return allow_http_localhost and (s.startswith("http://127.0.0.1") or s.startswith("http://localhost"))


def _host(url):
    """Host only, for logs (never the path/query, which may hold tokens)."""
    try:
        return urllib.parse.urlparse(url).netloc or "(bad url)"
    except Exception:
        return "(bad url)"


def rfc3339(ts):
    return datetime.fromtimestamp(ts or time.time(), timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def event_id(e):
    return f"{e.get('signature', '')}:{e.get('mint', '')}"


# ----- RSS -----------------------------------------------------------------
def _item(e, paid, now=None):
    sig = e.get("signature") or ""
    link = f"https://solscan.io/tx/{sig}" if sig else ""
    ts = rfc3339(e.get("time") or (now or time.time()))
    if paid:
        title = f"~${e['usd']:,.0f} {e.get('symbol', '?')} {short(e.get('from', ''))} -> {short(e.get('to', ''))}"
        desc = format_alert(e)
    else:
        title = f"Sampled large {e.get('symbol', 'asset')} transfer"
        desc = ("A sampled whale-sized transfer was seen. Exact size, route and counterparties are in the paid feed. "
                "Heuristic; may be a swap leg or internal move. Not advice.\n" + (link or ""))
    guid = xml_esc(event_id(e) or title)
    return (f"<item><title>{xml_esc(title)}</title><link>{xml_esc(link)}</link>"
            f"<guid isPermaLink=\"false\">{guid}</guid><pubDate>{ts}</pubDate>"
            f"<description>{xml_esc(desc)}</description></item>")


def render_rss(title, link, events, paid=True, now=None, description=""):
    items = "".join(_item(e, paid, now) for e in events[: (PAID_MAX if paid else TEASER_MAX)])
    desc = description or ("Paid subscriber feed of sampled Solana whale movements. Not financial advice."
                           if paid else
                           "Public teaser of sampled Solana whale movements (sizes withheld). Not financial advice.")
    return (f'<?xml version="1.0" encoding="UTF-8"?>\n'
            f'<rss version="2.0"><channel><title>{xml_esc(title)}</title>'
            f'<link>{xml_esc(link)}</link><description>{xml_esc(desc)}</description>'
            f'<lastBuildDate>{rfc3339(now or time.time())}</lastBuildDate>'
            f'{items}</channel></rss>\n')


def write_feeds(events, store, feeds_dir, public_link="https://example.invalid/solwhale-pro", now=None):
    """Write feeds/public.xml (teaser) and feeds/<token>.xml for each active subscriber. Returns paths written."""
    os.makedirs(feeds_dir, exist_ok=True)
    paths = {}
    pub = os.path.join(feeds_dir, "public.xml")
    with open(pub, "w") as f:
        f.write(render_rss("SolWhale Pro sampled whales (teaser)", public_link, events, paid=False, now=now))
    paths["public"] = pub
    for sid, rec in store.alert_subscribers(now):
        tok = rec.get("feed_token")
        if not tok:
            continue
        mine = [e for e in events if e.get("usd", 0) >= rec.get("min_usd", 50000)]
        path = os.path.join(feeds_dir, f"{tok}.xml")
        with open(path, "w") as f:
            f.write(render_rss("SolWhale Pro alerts", f"{public_link}/feeds/{tok}.xml", mine, paid=True, now=now))
        paths[sid] = path
    return paths


# ----- webhooks ------------------------------------------------------------
def sign_payload(secret, body, timestamp):
    """HMAC-SHA256 of '{timestamp}.{body}' as hex. Header: X-SolWhale-Signature: sha256=<hex>."""
    msg = f"{timestamp}.{body}".encode()
    return "sha256=" + hmac.new(secret.encode(), msg, hashlib.sha256).hexdigest()


def webhook_body(e):
    return json.dumps({
        "event": "whale_move",
        "usd": e.get("usd"), "amount": e.get("amount"), "symbol": e.get("symbol"),
        "mint": e.get("mint"), "from": e.get("from"), "to": e.get("to"),
        "signature": e.get("signature"), "slot": e.get("slot"), "time": e.get("time"),
        "programs": e.get("programs") or [],
    }, separators=(",", ":"), sort_keys=True)


class WebhookSender:
    def __init__(self, dry_run=True, out=print, timeout=15):
        self.dry_run = dry_run
        self.out, self.timeout = out, timeout
        self.sent = []

    def send(self, url, secret, event, now=None):
        if not valid_webhook_url(url):
            return {"ok": False, "error": "invalid webhook url"}
        if not secret:
            return {"ok": False, "error": "missing webhook secret"}
        ts = str(int(now or time.time()))
        body = webhook_body(event)
        sig = sign_payload(secret, body, ts)
        rec = {"host": _host(url), "bytes": len(body), "signature_header": "X-SolWhale-Signature"}
        self.sent.append(rec)
        if self.dry_run:
            self.out(f"[DRY-RUN] POST webhook host={rec['host']} bytes={rec['bytes']} "
                     f"sig=sha256=<redacted> ts={ts}")
            return {"ok": True, "dry_run": True, "host": rec["host"]}
        req = urllib.request.Request(url, body.encode(), {
            "Content-Type": "application/json",
            "User-Agent": "solwhale-pro/0.1",
            "X-SolWhale-Signature": sig,
            "X-SolWhale-Timestamp": ts,
        })
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                return {"ok": 200 <= r.status < 300, "status": r.status, "host": rec["host"]}
        except urllib.error.HTTPError as e:
            return {"ok": False, "status": e.code, "host": rec["host"], "error": f"http {e.code}"}
        except (urllib.error.URLError, TimeoutError, OSError, ValueError) as e:
            return {"ok": False, "host": rec["host"], "error": type(e).__name__}


def verify_signature(secret, body, timestamp, header, max_age=300, now=None):
    """Helper for subscribers (and tests) to check X-SolWhale-Signature."""
    if not header or not header.startswith("sha256="):
        return False
    expect = sign_payload(secret, body, str(timestamp))
    if not hmac.compare_digest(expect, header):
        return False
    try:
        age = abs((now or time.time()) - int(timestamp))
    except (TypeError, ValueError):
        return False
    return age <= max_age


# ----- email digest (compose + write; no SMTP unless explicitly live later) --
def compose_digest(email, events, min_usd=50000, now=None):
    ev = [e for e in events if e.get("usd", 0) >= min_usd]
    when = datetime.fromtimestamp(now or time.time(), timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    subject = f"SolWhale Pro daily digest: {len(ev)} sampled move(s) >= ${min_usd:,.0f} ({when})"
    lines = [subject, "", "This is your daily digest of sampled whale movements from recent finalized blocks, not a complete feed.",
             "Heuristic detection; a move may be a swap leg or an internal transfer. Not financial advice.", ""]
    if not ev:
        lines.append("No events above your threshold in this window.")
    for e in ev:
        lines += [format_alert(e), "-" * 40, ""]
    contact = "58av4qa1@mail.grokbot.com"
    try:
        from .config import load as _load_cfg
        contact = _load_cfg().get("contact_email") or contact
    except Exception:
        pass
    lines += ["Manage or cancel: contact " + contact + " with your order ID.",
              "You are receiving this because you paid for a 30-day alerts plan."]
    text = "\n".join(lines)
    html = ("<html><body><p>" + "</p><p>".join(
        xml_esc(x) if x else "&nbsp;" for x in text.split("\n")) + "</p></body></html>")
    return {"to": email, "subject": subject, "text": text, "html": html, "count": len(ev)}


def write_digest(digest, path):
    os.makedirs(os.path.dirname(os.path.abspath(path)) or ".", exist_ok=True)
    body = (f"To: {digest['to']}\nSubject: {digest['subject']}\nContent-Type: text/plain; charset=utf-8\n\n"
            + digest["text"] + "\n")
    with open(path, "w") as f:
        f.write(body)
    return path


def deliver_events(events, store, feeds_dir="feeds", digest_dir="digests",
                   webhook_sender=None, public_link="https://example.invalid/solwhale-pro", now=None, out=print):
    """Write daily email digest files. Paid RSS and webhook POSTs stay off at launch."""
    from .config import rss_and_webhooks_enabled
    now = now or time.time()
    rss_on = rss_and_webhooks_enabled()
    result = {"feeds": {}, "digests": {}, "webhooks": []}
    if rss_on:
        result["feeds"] = write_feeds(events, store, feeds_dir, public_link, now)
        sender = webhook_sender or WebhookSender(dry_run=True, out=out)
    else:
        sender = None
    day = datetime.fromtimestamp(now, timezone.utc).strftime("%Y%m%dT%H%M")
    os.makedirs(digest_dir, exist_ok=True)
    for sid, rec in store.alert_subscribers(now):
        email = rec.get("email")
        if valid_email(email):
            d = compose_digest(email, events, rec.get("min_usd", 50000), now)
            path = os.path.join(digest_dir, f"{sid}-{day}.eml")
            write_digest(d, path)
            result["digests"][sid] = path
            out(f"[DRY-RUN] email digest to {email}: {d['subject']} -> {path}")
        if not rss_on or sender is None:
            continue
        url, secret = rec.get("webhook_url"), rec.get("webhook_secret")
        if url and secret:
            for e in events:
                if e.get("usd", 0) >= rec.get("min_usd", 50000):
                    result["webhooks"].append(sender.send(url, secret, e, now=now))
    return result
