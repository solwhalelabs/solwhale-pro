"""Reads product.json: the ONLY editable place the receiving address (pay_to) and prices live.

At load time, pay_to is checked against the allowlisted Sales address. A swapped
product file or SOLWHALE_PRODUCT_JSON pointing at another address is refused.
"""
import json, os
from urllib.parse import quote

from .rpc import is_pubkey

DEFAULT_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "product.json")
# Allowlisted Sales address (Treasury-confirmed 28 Nov 2026). product.json remains the
# editable source; this constant is only the runtime check.
APPROVED_PAY_TO = "AqonEmRNsrRY3tSimigHpj2zYRgAZEJy9H6HtvQxNEg6"
# Launch delivery is the daily email digest only. Private RSS and signed webhooks
# are coming soon. This flag stays False; the environment cannot turn it on.
RSS_AND_WEBHOOKS_ENABLED = False


def rss_and_webhooks_enabled():
    """Sold launch-path gate. Always False at launch; env cannot override it."""
    raw = os.environ.get("RSS_AND_WEBHOOKS_ENABLED")
    if raw is None:
        raw = os.environ.get("ENABLE_RSS_AND_WEBHOOKS")
    if raw is not None and raw.strip().lower() not in ("", "0", "false", "no", "off"):
        raise ValueError(
            "RSS and signed webhooks are disabled on the sold launch path; "
            "the environment cannot enable them"
        )
    return bool(RSS_AND_WEBHOOKS_ENABLED)



def approved_pay_to():
    return APPROVED_PAY_TO


def assert_approved_pay_to(addr):
    if not is_pubkey(addr or ""):
        raise ValueError("product.json: pay_to is not a valid Solana address")
    if addr != APPROVED_PAY_TO:
        raise ValueError("product.json: pay_to is not the approved Sales address")


def load(path=None):
    with open(path or os.environ.get("SOLWHALE_PRODUCT_JSON") or DEFAULT_PATH) as f:
        cfg = json.load(f)
    assert_approved_pay_to(cfg.get("pay_to", ""))
    for k, p in cfg["products"].items():
        float(p["price_usdc"])
    return cfg


def solana_pay_url(order_id, product, asset="USDC", sol_usd=None, reference=None, cfg=None):
    """Build a Solana Pay transfer-request URL for an order. SOL amounts need `sol_usd` (quote at order time)."""
    cfg = cfg or load()
    assert_approved_pay_to(cfg.get("pay_to", ""))
    price = float(cfg["products"][product]["price_usdc"])
    if asset == "USDC":
        amount, extra = f"{price:.2f}", f"&spl-token={cfg['assets']['USDC']['mint']}"
    elif asset == "SOL":
        if not sol_usd or sol_usd <= 0:
            raise ValueError("sol_usd quote required for SOL")
        amount, extra = f"{price / sol_usd:.6f}", ""
    else:
        raise ValueError("asset must be USDC or SOL")
    url = f"solana:{cfg['pay_to']}?amount={amount}{extra}"
    if reference:
        url += f"&reference={reference}"
    return url + f"&label={quote(cfg['name'])}&message={quote(order_id)}&memo={quote(order_id)}"
