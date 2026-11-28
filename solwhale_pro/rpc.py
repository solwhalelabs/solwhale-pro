"""Minimal Solana JSON-RPC client (stdlib).

There is no built-in default endpoint: pass an explicit URL or set SOLANA_RPC_URL. The URL must be
https (plain http is accepted only for loopback hosts, for tests or a local validator).
The URL may embed an API key, so it is never printed, logged, or included in exceptions or reports.
"""
import json, os, threading, time, urllib.error, urllib.parse, urllib.request

# Host of the free shared public endpoint. Used only to keep our request rate low when the operator points at it.
PUBLIC_RPC_HOST = "api.mainnet-beta.solana.com"
_LOOPBACK_HOSTS = ("localhost", "127.0.0.1", "::1")
SYSTEM_PROGRAM = "11111111111111111111111111111111"
TOKEN_PROGRAM = "TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA"
TOKEN_2022_PROGRAM = "TokenzQdBNbLqP5VEhdkAS6EPFLC1PHnBqCXEpPxuEb"
B58 = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"


class RpcError(Exception):
    """Sanitised RPC failure: never contains the endpoint URL."""


def validate_rpc_url(url):
    """Return the stripped RPC URL, or raise RpcError (the message never includes the URL)."""
    text = "" if url is None else str(url).strip()
    if not text:
        raise RpcError("RPC URL is missing or empty; pass an https URL or set SOLANA_RPC_URL")
    try:
        parsed = urllib.parse.urlparse(text)
        scheme, host = (parsed.scheme or "").lower(), (parsed.hostname or "").lower()
    except ValueError:
        raise RpcError("RPC URL is not a valid URL") from None
    if not host:
        raise RpcError("RPC URL must include a host and use https")
    if scheme == "https" or (scheme == "http" and host in _LOOPBACK_HOSTS):
        return text
    raise RpcError("RPC URL must use https (http is allowed only for loopback hosts)")


def b58decode(s):
    """Decode a base58 string to bytes (no checksum)."""
    n = 0
    for c in s:
        n = n * 58 + B58.index(c)
    raw = n.to_bytes((n.bit_length() + 7) // 8, "big") if n else b""
    return b"\0" * (len(s) - len(s.lstrip("1"))) + raw


def b58encode(raw):
    n = int.from_bytes(raw, "big")
    s = ""
    while n:
        n, m = divmod(n, 58)
        s = B58[m] + s
    return "1" * (len(raw) - len(raw.lstrip(b"\0"))) + s


def is_pubkey(s):
    """True if s is a base58 string that decodes to exactly 32 bytes."""
    if not isinstance(s, str) or not (32 <= len(s) <= 44) or any(c not in B58 for c in s):
        return False
    try:
        return len(b58decode(s)) == 32
    except (ValueError, KeyError):
        return False


class Rpc:
    def __init__(self, url=None, max_rps=8.0, retries=4, timeout=45):
        self._url = validate_rpc_url(url if url is not None else os.environ.get("SOLANA_RPC_URL"))
        self.keyed = (urllib.parse.urlparse(self._url).hostname or "").lower() != PUBLIC_RPC_HOST
        self.max_rps = max_rps if self.keyed else min(max_rps, 2.0)
        self.retries, self.timeout = retries, timeout
        self._lock, self._last = threading.Lock(), 0.0
        self.calls = 0

    def __repr__(self):  # never leak the URL via repr/debugging
        return "Rpc(<keyed endpoint>)" if self.keyed else "Rpc(<public endpoint>)"

    @property
    def label(self):
        return "configured RPC (SOLANA_RPC_URL)" if self.keyed else "public Solana RPC"

    def _throttle(self):
        with self._lock:
            wait = self._last + 1.0 / self.max_rps - time.monotonic()
            if wait > 0:
                time.sleep(wait)
            self._last = time.monotonic()

    def call(self, method, params=None, soft=False):
        """Return result, or None for a missing/skipped item. Raises RpcError after retries unless soft."""
        body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params or []}).encode()
        why = "unknown"
        for i in range(self.retries):
            self._throttle()
            self.calls += 1
            try:
                req = urllib.request.Request(self._url, body, {"content-type": "application/json",
                                                               "user-agent": "solwhale-pro/0.1"})
                with urllib.request.urlopen(req, timeout=self.timeout) as r:
                    d = json.load(r)
                if "error" in d:
                    code = (d["error"] or {}).get("code")
                    if code in (-32009, -32007, -32004):
                        return None
                    why = f"rpc error code {code}"
                    if code in (429, -32005):
                        time.sleep(1.5 * (i + 1))
                    elif code in (-32602, -32600, -32601):
                        break
                    continue
                return d.get("result")
            except urllib.error.HTTPError as e:
                why = f"http {e.code}"
                time.sleep(1.5 * (i + 1))
            except (urllib.error.URLError, TimeoutError, ValueError, OSError) as e:
                why = type(e).__name__
                time.sleep(1.0 * (i + 1))
        if soft:
            return None
        raise RpcError(f"{method} failed ({why})")

    # convenience wrappers -------------------------------------------------
    def account(self, addr):
        r = self.call("getAccountInfo", [addr, {"encoding": "jsonParsed"}])
        return (r or {}).get("value")

    def multiple_accounts(self, addrs):
        out = []
        for i in range(0, len(addrs), 100):
            r = self.call("getMultipleAccounts", [addrs[i:i + 100], {"encoding": "jsonParsed"}], soft=True)
            out += (r or {}).get("value") or [None] * len(addrs[i:i + 100])
        return out

    def signatures(self, addr, limit=100, before=None):
        opts = {"limit": limit}
        if before:
            opts["before"] = before
        return self.call("getSignaturesForAddress", [addr, opts], soft=True) or []

    def transaction(self, sig):
        """Fetch one transaction. Always requests commitment 'finalized' (fail closed if it is not)."""
        return self.call("getTransaction", [sig, {
            "encoding": "jsonParsed",
            "commitment": "finalized",
            "maxSupportedTransactionVersion": 0,
        }], soft=True)

    def token_accounts_by_owner(self, owner, program):
        r = self.call("getTokenAccountsByOwner", [owner, {"programId": program}, {"encoding": "jsonParsed"}], soft=True)
        return (r or {}).get("value") or []

    def program_accounts(self, program, filters, encoding="base64"):
        """getProgramAccounts; returns [] on failure. Never logs the endpoint."""
        r = self.call("getProgramAccounts", [program, {"encoding": encoding, "filters": filters}], soft=True)
        return r or []
