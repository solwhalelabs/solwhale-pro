"""Render SolWhale Watch customer email templates.

The payment address is read from product.json (pay_to) at render time.
Templates must use the {pay_to} placeholder and must not hard-code an address.
This module only renders text; it does not send mail.
"""
from __future__ import annotations

import argparse
import os
import sys
import string

from . import config

TEMPLATE_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "templates",
    "email",
)

# Exact customer-facing terms. Do not paraphrase in the templates.
REFUND_TERMS = (
    "No cash refunds. Overpayments are credited as extra reports or alert time. "
    "A verified order not delivered within 24h is delivered or credited. "
    "Late payments are reviewed by hand. Refund requests are reviewed, with no promise of a refund."
)
MISSED_DIGEST_CREDIT = "A missed digest day is credited as an extra day."

TEMPLATES = {
    "order_details": "order_details.txt",
    "payment_received": "payment_received.txt",
    "alerts_activated": "alerts_activated.txt",
    "credit_notice": "credit_notice.txt",
    "underpaid_or_late": "underpaid_or_late.txt",
    "generic_answer": "generic_answer.txt",
    "forwarded_to_team": "forwarded_to_team.txt",
    "daily_alert_digest": "daily_alert_digest.txt",
}

# Placeholders the sender must supply (not taken from product.json alone).
REQUIRED = {
    "order_details": (
        "order_id", "product_title", "amount", "amount_usdc",
        "sol_quote_note", "solana_pay_url", "memo", "reference",
    ),
    "payment_received": (
        "order_id", "product_title", "target", "delivery_note",
    ),
    "alerts_activated": (
        "order_id", "alerts_until", "email",
    ),
    "credit_notice": (
        "order_id", "reason", "credit_description", "credit_details",
    ),
    "underpaid_or_late": (
        "order_id", "situation", "expected_amount", "received_amount",
        "shortfall", "solana_pay_url", "memo", "reference",
    ),
    "generic_answer": ("order_ref", "answer"),
    "forwarded_to_team": ("order_ref",),
    "daily_alert_digest": ("digest_date", "alerts_until", "sampled_moves"),
}

# Templates that must contain REFUND_TERMS verbatim.
TERMS_TEMPLATES = (
    "order_details",
    "payment_received",
    "alerts_activated",
    "credit_notice",
    "underpaid_or_late",
)


class _Values(dict):
    def __missing__(self, key):
        raise KeyError("missing template placeholder: {{{}}}".format(key))


def template_path(name):
    if name not in TEMPLATES:
        raise KeyError("unknown email template: {}".format(name))
    return os.path.join(TEMPLATE_DIR, TEMPLATES[name])


def load_template(name):
    path = template_path(name)
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def placeholders(text):
    names = []
    for _, field, _, _ in string.Formatter().parse(text):
        if field and field not in names:
            names.append(field)
    return names


def base_values(cfg=None, product_id=None):
    """Values that always come from product.json (pay_to, contact, quote window)."""
    cfg = cfg or config.load()
    values = {
        "pay_to": cfg["pay_to"],
        "contact_email": cfg["contact_email"],
        "quote_valid_minutes": str(cfg["sol_quote_valid_minutes"]),
    }
    if product_id:
        product = cfg["products"][product_id]
        values["product_id"] = product_id
        values["product_title"] = product["title"]
        values["amount_usdc"] = product["price_usdc"]
    return values


def render(name, values=None, cfg=None, product_id=None, **overrides):
    text = load_template(name)
    merged = base_values(cfg=cfg, product_id=product_id)
    if values:
        merged.update(values)
    merged.update(overrides)
    return text.format_map(_Values(merged))


def _demo_values(cfg, product_id=None):
    product = cfg["products"].get(product_id, cfg["products"]["wallet_report"])
    return {
        "order_id": "SWP-DEMO0001",
        "product_title": product["title"],
        "amount": "{} USDC".format(product["price_usdc"]),
        "amount_usdc": product["price_usdc"],
        "sol_quote_note": "No SOL quote is attached to this preview.",
        "solana_pay_url": config.solana_pay_url(
            "SWP-DEMO0001", product_id or "wallet_report", "USDC",
            reference="PreviewReferenceDoNotPay", cfg=cfg,
        ),
        "memo": "SWP-DEMO0001",
        "reference": "PreviewReferenceDoNotPay",
        "target": "(preview)",
        "delivery_note": "Preview only: a report link or attachments would appear here. This preview is not a report.",
        "alerts_until": "preview end date",
        "email": "preview@example.com",
        "reason": "preview reason",
        "credit_description": "preview credit",
        "credit_details": "",
        "situation": "Preview only: the payment situation would be described here.",
        "expected_amount": "0 USDC",
        "received_amount": "0 USDC",
        "shortfall": "0 USDC",
        "order_ref": " (order SWP-DEMO0001)",
        "answer": "Preview only: the answer to the customer's question would appear here.",
        "digest_date": "preview date",
        "sampled_moves": "Preview only: that day's sampled moves would appear here.",
    }


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Render a SolWhale Watch customer email template (does not send mail)."
    )
    parser.add_argument("name", choices=sorted(TEMPLATES))
    parser.add_argument("--product", dest="product_id", default=None,
                        help="product id in product.json (fills title and amount_usdc)")
    args = parser.parse_args(argv)
    cfg = config.load()
    sys.stdout.write(render(args.name, _demo_values(cfg, args.product_id),
                            cfg=cfg, product_id=args.product_id))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
