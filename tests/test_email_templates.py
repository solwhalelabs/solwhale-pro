from unittest import mock
import json
import os
import tempfile
import unittest

from fakes import W
from solwhale_pro import config, email_templates as et


FIXTURES = {
    "order_details": {
        "order_id": "SWP-AB12CD34",
        "product_title": "Wallet intelligence report (1 wallet)",
        "amount": "5 USDC",
        "amount_usdc": "5",
        "sol_quote_note": "Quoted SOL amount: 0.100000 SOL, valid until 12:00.",
        "solana_pay_url": "solana:PLACEHOLDER?amount=5.00",
        "memo": "SWP-AB12CD34",
        "reference": "RefABC",
    },
    "payment_received": {
        "order_id": "SWP-AB12CD34",
        "product_title": "Wallet intelligence report (1 wallet)",
        "target": W,
        "delivery_note": "The HTML and Markdown files are attached.",
    },
    "alerts_activated": {
        "order_id": "SWP-ALRT0001",
        "alerts_until": "2026-12-28",
        "email": "buyer@example.com",
    },
    "credit_notice": {
        "order_id": "SWP-AB12CD34",
        "reason": "overpayment",
        "credit_description": "1 extra report credit",
        "credit_details": "Credits remaining: 2.",
    },
    "underpaid_or_late": {
        "order_id": "SWP-AB12CD34",
        "situation": "The payment received is below the amount due.",
        "expected_amount": "5 USDC",
        "received_amount": "3 USDC",
        "shortfall": "2 USDC",
        "solana_pay_url": "solana:PLACEHOLDER?amount=2.00",
        "memo": "SWP-AB12CD34",
        "reference": "RefABC",
    },
    "generic_answer": {
        "order_ref": " (order SWP-AB12CD34)",
        "answer": "Your order ID is SWP-AB12CD34.",
    },
    "forwarded_to_team": {
        "order_ref": " (order SWP-AB12CD34)",
    },
    "daily_alert_digest": {
        "digest_date": "28 Nov 2026",
        "alerts_until": "2026-12-28",
        "sampled_moves": "- 12:00 UTC: 50,000 USDC move (sampled).",
    },
}


def _render_all(cfg=None):
    cfg = cfg or config.load()
    out = {}
    for name in et.TEMPLATES:
        values = dict(FIXTURES[name])
        if "solana_pay_url" in values:
            values["solana_pay_url"] = values["solana_pay_url"].replace(
                "solana:PLACEHOLDER", "solana:{}".format(cfg["pay_to"])
            )
        out[name] = et.render(name, values, cfg=cfg)
    return out


class TestEmailTemplates(unittest.TestCase):
    def test_all_eight_templates_exist(self):
        self.assertEqual(len(et.TEMPLATES), 8)
        for name, filename in et.TEMPLATES.items():
            path = os.path.join(et.TEMPLATE_DIR, filename)
            self.assertTrue(os.path.isfile(path), path)
            self.assertTrue(et.load_template(name).strip())

    def test_required_placeholders_present(self):
        for name, required in et.REQUIRED.items():
            found = et.placeholders(et.load_template(name))
            for key in required:
                self.assertIn(key, found, "{} missing {{{}}}".format(name, key))
            self.assertIn("contact_email", found)

    def test_pay_to_is_placeholder_in_sources(self):
        cfg = config.load()
        pay_to = cfg["pay_to"]
        for name in et.TEMPLATES:
            source = et.load_template(name)
            self.assertNotIn(pay_to, source, "{} hard-codes pay_to".format(name))
        with open(os.path.join(et.TEMPLATE_DIR, "README.md"), encoding="utf-8") as fh:
            self.assertNotIn(pay_to, fh.read())
        order = et.load_template("order_details")
        under = et.load_template("underpaid_or_late")
        self.assertIn("{pay_to}", order)
        self.assertIn("{pay_to}", under)

    def test_render_uses_pay_to_from_product_json(self):
        cfg = config.load()
        rendered = _render_all(cfg)
        self.assertIn(cfg["pay_to"], rendered["order_details"])
        self.assertIn(cfg["pay_to"], rendered["underpaid_or_late"])
        self.assertIn(cfg["contact_email"], rendered["order_details"])
        # Digest and holding reply do not need the payment address.
        self.assertNotIn(cfg["pay_to"], rendered["daily_alert_digest"])
        self.assertNotIn(cfg["pay_to"], rendered["forwarded_to_team"])
        self.assertNotIn(cfg["pay_to"], rendered["generic_answer"])

    def test_swap_pay_to_changes_rendered_output(self):
        cfg = config.load()
        cfg = json.loads(json.dumps(cfg))
        cfg["pay_to"] = W
        path = os.path.join(tempfile.mkdtemp(), "p.json")
        with open(path, "w") as fh:
            json.dump(cfg, fh)
        with mock.patch.object(config, "APPROVED_PAY_TO", W):
            loaded = config.load(path)
        text = et.render("order_details", FIXTURES["order_details"], cfg=loaded)
        # The fixture URL still has PLACEHOLDER; the Payment address line must use W.
        self.assertIn("Payment address: {}".format(W), text)
        original = config.load()["pay_to"]
        if original != W:
            self.assertNotIn("Payment address: {}".format(original), text)

    def test_refund_terms_are_exact(self):
        self.assertEqual(
            et.REFUND_TERMS,
            "No cash refunds. Overpayments are credited as extra reports or alert time. "
            "A verified order not delivered within 24h is delivered or credited. "
            "Late payments are reviewed by hand. Refund requests are reviewed, with no promise of a refund.",
        )
        self.assertEqual(et.MISSED_DIGEST_CREDIT, "A missed digest day is credited as an extra day.")
        for name in et.TERMS_TEMPLATES:
            source = et.load_template(name)
            self.assertIn(et.REFUND_TERMS, source, name)
            self.assertNotIn("full refund", source.lower())
            self.assertNotIn("made good", source.lower())
        for name in ("alerts_activated", "credit_notice"):
            self.assertIn(et.MISSED_DIGEST_CREDIT, et.load_template(name))
        digest = et.load_template("daily_alert_digest")
        self.assertNotIn(et.REFUND_TERMS, digest)
        self.assertNotIn(et.MISSED_DIGEST_CREDIT, digest)
        forwarded = et.load_template("forwarded_to_team")
        self.assertNotIn("refund", forwarded.lower())

    def test_every_template_signs_as_solwhale_watch(self):
        rendered = _render_all()
        for name, text in rendered.items():
            self.assertIn("\nSolWhale Watch\n", text, name)
            self.assertNotIn("sks1578", text)

    def test_report_and_digest_disclaimers(self):
        report = _render_all()["payment_received"]
        self.assertIn("not financial", report.lower())
        self.assertIn("on-chain data only", report.lower())
        self.assertNotIn("DexScreener", report)
        digest = _render_all()["daily_alert_digest"]
        self.assertIn("sampled, not complete", digest)
        self.assertIn("on-chain data only", digest)
        self.assertIn("not financial advice", digest.lower())
        self.assertIn("2026-12-28", digest)  # plan end date
        self.assertIn("50,000 USDC move (sampled).", digest)
        # Digest stays narrow: no payment, upsell, web page, or telegram.
        for banned in ("solana:", "Solana Pay", "web page", "Telegram", "/redeem", "buy now", "upgrade"):
            self.assertNotIn(banned, digest)

    def test_alerts_activation_has_no_web_page(self):
        source = et.load_template("alerts_activated")
        self.assertNotIn("web page", source.lower())
        self.assertNotIn("{page_url}", source)
        self.assertIn("one email digest per day", source)
        self.assertIn("sampled, not complete", source)
        self.assertIn("on-chain data only", source)

    def test_templates_do_not_mention_rss_or_webhooks(self):
        """Customer emails are email-only: no RSS or webhook mention at all."""
        for name in et.TEMPLATES:
            lower = et.load_template(name).lower()
            self.assertNotIn("rss", lower, name)
            self.assertNotIn("webhook", lower, name)
            self.assertNotIn("coming soon", lower, name)
        rendered = _render_all()
        for name, text in rendered.items():
            self.assertNotIn("rss", text.lower(), name)
            self.assertNotIn("webhook", text.lower(), name)
        self.assertNotIn("feeds/", rendered["alerts_activated"])

    def test_forwarded_promises_nothing(self):
        text = _render_all()["forwarded_to_team"]
        self.assertIn("only confirms that we received", text)
        self.assertNotIn("will refund", text.lower())
        self.assertNotIn("we will", text.lower())
        self.assertNotIn("approved", text.lower())

    def test_no_telegram_or_profit_promises(self):
        rendered = _render_all()
        for name, text in rendered.items():
            lower = text.lower()
            self.assertNotIn("telegram", lower, name)
            self.assertNotIn("/redeem", lower, name)
            self.assertNotIn("botfather", lower, name)
            self.assertNotIn("guaranteed", lower, name)
            self.assertNotIn("profit from", lower, name)
            self.assertNotIn("financial advice to", lower, name)

    def test_missing_placeholder_raises(self):
        with self.assertRaises(KeyError) as ctx:
            et.render("generic_answer", {"order_ref": ""})
        self.assertIn("answer", str(ctx.exception))

    def test_cli_preview_does_not_send(self):
        import io
        from contextlib import redirect_stdout
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = et.main(["daily_alert_digest"])
        self.assertEqual(rc, 0)
        out = buf.getvalue()
        self.assertIn("SolWhale Watch", out)
        self.assertIn("sampled, not complete", out)


if __name__ == "__main__":
    unittest.main()
