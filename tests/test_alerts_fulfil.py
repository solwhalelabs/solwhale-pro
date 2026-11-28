import json, os, tempfile, time, unittest
from unittest import mock

from fakes import *
from solwhale_pro import alerts, cli, fulfil, store


class TestAlerts(unittest.TestCase):
    def test_events_priced_and_filtered(self):
        def fake_extract(tx, slot, bt, floor, tf):
            return ([{"kind": "SOL", "mint": "So11111111111111111111111111111111111111112", "symbol": "SOL", "amount": 600,
                      "from": W, "to": OTHER, "signature": "A", "programs": []}],
                    [{"kind": "TOKEN", "mint": USDC, "symbol": "USDC", "amount": 70000, "from": W, "to": OTHER, "signature": "B", "programs": []},
                     {"kind": "TOKEN", "mint": TOK, "symbol": "JUP", "amount": 10 ** 9, "from": W, "to": OTHER, "signature": "C", "programs": []}])
        ev = alerts.events_from_block({"transactions": [{}], "blockTime": 1}, 5, FakePricer(100.0), 50000, extract=fake_extract)
        self.assertEqual([e["signature"] for e in ev], ["B", "A"])   # unpriced token C dropped, sorted by USD
        self.assertEqual(ev[0]["usd"], 70000)

    def test_format_has_disclaimer_and_link(self):
        t = alerts.format_alert({"usd": 1234, "amount": 5, "symbol": "SOL", "from": W, "to": OTHER, "signature": "SIG", "programs": ["System"]})
        self.assertIn("solscan.io/tx/SIG", t)
        self.assertIn("Not advice", t)


class TestFulfil(unittest.TestCase):
    def test_idempotent_and_validated(self):
        d = tempfile.mkdtemp()
        calls = []

        def fake_generate(kind, target, out, rpc=None):
            calls.append(kind)
            os.makedirs(out, exist_ok=True)
            return {"paths": {"md": out + "/r.md", "html": out + "/r.html"}, "report": {"generated": "now"}}
        state = tempfile.mkdtemp()
        from solwhale_pro import config
        rec = {"product": "wallet_report", "status": "paid", "tx": "SIG-F",
               "email": "a@b.com", "matched_by": "memo", "memo": "SWP-ABCDEF12",
               "pay_to": config.approved_pay_to()}
        os.makedirs(state, exist_ok=True)
        with open(os.path.join(state, "paid_orders.json"), "w") as fh:
            json.dump({"SWP-ABCDEF12": rec}, fh)
        okc = lambda r: (True, None)
        with mock.patch.object(fulfil, "generate", fake_generate):
            o = {"order_id": "SWP-ABCDEF12", "product": "wallet_report", "target": W, "email": "a@b.com"}
            r1 = fulfil.fulfil_order(o, d, state_dir=state, confirm=okc)
            r2 = fulfil.fulfil_order(o, d, state_dir=state, confirm=okc)
            self.assertEqual(r1["status"], "ok")
            self.assertEqual(r1, r2)
            self.assertEqual(calls, ["wallet"])      # generated once
            self.assertEqual(fulfil.fulfil_order({**o, "order_id": "bad"}, d, state_dir=state, confirm=okc)["status"], "error")
            self.assertEqual(fulfil.fulfil_order({**o, "order_id": "SWP-ZZZZZZ11", "target": "x", "email": "a@b.com"}, d, state_dir=state, confirm=okc)["status"], "error")
            self.assertEqual(fulfil.fulfil_order({**o, "order_id": "SWP-ZZZZZZ12", "product": "alerts_30d"}, d, state_dir=state, confirm=okc)["status"], "error")  # unpaid / no email


class TestRepoHygiene(unittest.TestCase):
    def test_no_secrets_committed(self):
        import re
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        pats = [re.compile(r"api-key=[A-Za-z0-9-]{8,}"), re.compile(r"\b\d{8,10}:[A-Za-z0-9_-]{30,}\b"),
                re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY"), re.compile(r"\[\s*\d{1,3}(\s*,\s*\d{1,3}){31,}\s*\]")]
        for d, dirs, fs in os.walk(root):
            dirs[:] = [x for x in dirs if x not in ("__pycache__", ".git", "reports", "state", "orders")]
            for f in fs:
                if f.endswith((".pyc",)):
                    continue
                with open(os.path.join(d, f), errors="ignore") as fh:
                    txt = fh.read()
                for p in pats:
                    self.assertIsNone(p.search(txt), f"{f} matches {p.pattern}")


if __name__ == "__main__":
    unittest.main()
