import json, os, re, unittest
from fakes import *
from solwhale_pro import config
from solwhale_pro.rpc import is_pubkey

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class TestConfig(unittest.TestCase):
    def test_product_json_valid(self):
        cfg = config.load()
        self.assertTrue(is_pubkey(cfg["pay_to"]))
        for k in ("wallet_report", "token_report", "bundle_5", "alerts_30d"):
            self.assertGreater(float(cfg["products"][k]["price_usdc"]), 0)

    def test_pay_to_only_in_product_json_and_allowlist(self):
        pay_to = config.load()["pay_to"]
        self.assertEqual(pay_to, config.approved_pay_to())
        # product.json is the editable source; config.py may contain the allowlist constant only.
        for d, dirs, fs in os.walk(ROOT):
            dirs[:] = [x for x in dirs if x not in ("__pycache__", ".git", "reports", "state", "orders")]
            for f in fs:
                if f in ("product.json", "config.py") or f.endswith(".pyc"):
                    continue
                with open(os.path.join(d, f), errors="ignore") as fh:
                    self.assertNotIn(pay_to, fh.read(), f"{f} hard-codes pay_to")

    def test_allowlist_refuses_any_other_pay_to(self):
        import tempfile
        cfg = config.load()
        cfg["pay_to"] = W
        p = os.path.join(tempfile.mkdtemp(), "p.json")
        with open(p, "w") as fh:
            json.dump(cfg, fh)
        with self.assertRaises(ValueError) as cm:
            config.load(p)
        self.assertIn("approved Sales", str(cm.exception))
        with self.assertRaises(ValueError):
            config.solana_pay_url("SWP-ABCD1234", "token_report", cfg=cfg)

    def test_swap_address_in_one_place(self):
        # Editing product.json is the only way to change the advertised address, but
        # a swapped value that is not the allowlisted Sales address is refused.
        import tempfile
        cfg = config.load()
        cfg["pay_to"] = W
        p = os.path.join(tempfile.mkdtemp(), "p.json")
        with open(p, "w") as fh:
            json.dump(cfg, fh)
        with self.assertRaises(ValueError):
            config.load(p)

    def test_invalid_pay_to_rejected(self):
        import tempfile
        cfg = config.load(); cfg["pay_to"] = "nope"
        p = os.path.join(tempfile.mkdtemp(), "p.json")
        with open(p, "w") as fh:
            json.dump(cfg, fh)
        with self.assertRaises(ValueError):
            config.load(p)

    def test_urls(self):
        cfg = config.load()
        u = config.solana_pay_url("SWP-ABCD1234", "wallet_report", "USDC", reference="REF1", cfg=cfg)
        self.assertIn("amount=5.00", u)
        self.assertIn(f"spl-token={cfg['assets']['USDC']['mint']}", u)
        self.assertIn("memo=SWP-ABCD1234", u)
        s = config.solana_pay_url("SWP-ABCD1234", "wallet_report", "SOL", sol_usd=50.0, cfg=cfg)
        self.assertIn("amount=0.100000", s)
        self.assertNotIn("spl-token", s)
        with self.assertRaises(ValueError):
            config.solana_pay_url("SWP-ABCD1234", "wallet_report", "SOL", cfg=cfg)
        with self.assertRaises(ValueError):
            config.solana_pay_url("SWP-ABCD1234", "wallet_report", "DOGE", cfg=cfg)

    def test_alerts_launch_is_daily_digest_only(self):
        p = config.load()["products"]["alerts_30d"]
        self.assertIn("daily email digest", p["title"].lower())
        self.assertNotIn("rss", p["title"].lower())
        self.assertNotIn("webhook", p["title"].lower())
        desc = (p.get("description") or "").lower()
        self.assertIn("daily", desc)
        self.assertIn("email only", desc)
        self.assertIn("not offered", desc)
        self.assertIn("rss", desc)
        self.assertIn("webhook", desc)

    def test_order_path_has_no_qr(self):
        """Payment emails and the Solana Pay helper give a link and amount, not a QR code."""
        import os
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        url = config.solana_pay_url("SWP-ABCD1234", "wallet_report", "USDC")
        self.assertTrue(url.startswith("solana:"))
        self.assertNotIn("qr", url.lower())
        for rel in ("templates/email/order_details.txt", "solwhale_pro/email_templates.py",
                    "solwhale_pro/config.py"):
            with open(os.path.join(root, rel), errors="ignore") as fh:
                src = fh.read().lower()
            self.assertNotIn("qr", src, rel)
            self.assertNotIn("qrcode", src, rel)

    def test_store_products_match_config(self):

        from solwhale_pro import store
        cfg = config.load()
        self.assertEqual(set(store.PRODUCTS), set(cfg["products"]))


if __name__ == "__main__":
    unittest.main()
