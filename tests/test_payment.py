"""Verifier-confirmed fulfilment: never trust paid_orders.json alone; never serve by order ID only."""
import json, os, tempfile, unittest
from unittest import mock

from fakes import W, FakeRpc, tx
from solwhale_pro import config, fulfil
from solwhale_pro.payment import confirm_on_chain, require_verified_payment, structural_proof
from solwhale_pro.store import Store

PAY = config.approved_pay_to()
MEMO_PROGRAM = "MemoSq4gqABAXKb96qnH8TysNcWxMyWCqXgDLGmfcHr"
MEMO_PROGRAM_V1 = "Memo1UhkJRfHyvLMcVucJwxXeuD728EqVDDwQDxFMNo"
OK = lambda rec: (True, None)


def paid(oid, product, email, **kw):
    rec = {"product": product, "status": "paid", "tx": kw.pop("tx", "SIG-" + oid),
           "email": email, "matched_by": kw.pop("matched_by", "memo"), "memo": oid,
           "pay_to": PAY, "asset": "USDC"}
    rec.update(kw)
    return rec


def memo_tx(oid, pay_to=PAY, payer=W, failed=False, received=True, program_id=MEMO_PROGRAM):
    pre, post = ([1_000_000, 0], [900_000, 100_000]) if received else ([1_000_000, 50], [900_000, 50])
    return {"transaction": {"message": {
        "accountKeys": [{"pubkey": payer}, {"pubkey": pay_to}],
        "instructions": [{"programId": program_id, "parsed": oid}]}},
        "meta": {"err": {"InstructionError": [0, "x"]} if failed else None,
                 "preBalances": pre, "postBalances": post,
                 "preTokenBalances": [], "postTokenBalances": []},
        "confirmationStatus": "finalized"}


def ref_tx(reference, pay_to=PAY, payer=W):
    return {"transaction": {"message": {
        "accountKeys": [{"pubkey": payer}, {"pubkey": pay_to}, {"pubkey": reference}],
        "instructions": []}},
        "meta": {"err": None, "preBalances": [1_000_000, 0, 0], "postBalances": [900_000, 100_000, 0],
                 "preTokenBalances": [], "postTokenBalances": []},
        "confirmationStatus": "finalized"}


class TestStructuralProof(unittest.TestCase):
    def test_amount_match_is_rejected(self):
        rec = paid("SWP-ABCDEF12", "wallet_report", "a@b.com", matched_by="amount")
        self.assertIn("reference or memo", structural_proof(rec, "SWP-ABCDEF12", "a@b.com"))
        rec = paid("SWP-ABCDEF12", "wallet_report", "a@b.com", matched_by="unique_cents")
        self.assertIn("reference or memo", structural_proof(rec, "SWP-ABCDEF12", "a@b.com"))

    def test_missing_tx_or_email_or_wrong_email(self):
        rec = paid("SWP-ABCDEF12", "wallet_report", "a@b.com")
        rec.pop("tx")
        self.assertIn("transaction signature", structural_proof(rec, "SWP-ABCDEF12", "a@b.com"))
        rec = paid("SWP-ABCDEF12", "wallet_report", "a@b.com")
        rec.pop("email")
        self.assertIn("delivery email", structural_proof(rec, "SWP-ABCDEF12", "a@b.com"))
        rec = paid("SWP-ABCDEF12", "wallet_report", "a@b.com")
        self.assertIn("does not match", structural_proof(rec, "SWP-ABCDEF12", "eve@example.com"))
        self.assertIsNone(structural_proof(rec, "SWP-ABCDEF12", "A@B.com"))


class TestConfirmOnChain(unittest.TestCase):
    def test_memo_and_reference_and_failures(self):
        oid, sig = "SWP-ABCDEF12", "SIG1"
        rec = paid(oid, "wallet_report", "a@b.com", tx=sig, matched_by="memo")
        rpc = FakeRpc(txs={sig: memo_tx(oid)})
        self.assertEqual(confirm_on_chain(rec, oid, rpc, PAY), (True, None))

        rec_ref = paid(oid, "wallet_report", "a@b.com", tx=sig, matched_by="reference",
                       reference="Ref11111111111111111111111111111111111111111")
        rpc2 = FakeRpc(txs={sig: ref_tx(rec_ref["reference"])})
        self.assertEqual(confirm_on_chain(rec_ref, oid, rpc2, PAY), (True, None))

        rpc_fail = FakeRpc(txs={sig: memo_tx(oid, failed=True)})
        ok, err = confirm_on_chain(rec, oid, rpc_fail, PAY)
        self.assertFalse(ok)
        self.assertIn("failed", err)

        rpc_norecv = FakeRpc(txs={sig: memo_tx(oid, received=False)})
        ok, err = confirm_on_chain(rec, oid, rpc_norecv, PAY)
        self.assertFalse(ok)
        self.assertIn("Sales", err)

        # a tx that pays pay_to but has neither memo nor reference must not confirm
        bare = {"transaction": {"message": {"accountKeys": [{"pubkey": W}, {"pubkey": PAY}], "instructions": []}},
                "meta": {"err": None, "preBalances": [1, 0], "postBalances": [0, 1],
                         "preTokenBalances": [], "postTokenBalances": []},
                "confirmationStatus": "finalized"}
        rpc_bare = FakeRpc(txs={sig: bare})
        ok, err = confirm_on_chain(rec, oid, rpc_bare, PAY)
        self.assertFalse(ok)

    def test_requires_finalized_and_fails_closed(self):
        oid, sig = "SWP-ABCDEF12", "SIG1"
        rec = paid(oid, "wallet_report", "a@b.com", tx=sig, matched_by="memo")

        confirmed = memo_tx(oid)
        confirmed["confirmationStatus"] = "confirmed"
        ok, err = confirm_on_chain(rec, oid, FakeRpc(txs={sig: confirmed}), PAY)
        self.assertFalse(ok)
        self.assertIn("not finalized", err)

        missing = memo_tx(oid)
        missing.pop("confirmationStatus")
        ok, err = confirm_on_chain(rec, oid, FakeRpc(txs={sig: missing}), PAY)
        self.assertFalse(ok)
        self.assertIn("not finalized", err)

        processed = memo_tx(oid)
        processed["confirmationStatus"] = "processed"
        ok, err = confirm_on_chain(rec, oid, FakeRpc(txs={sig: processed}), PAY)
        self.assertFalse(ok)

        ok, err = confirm_on_chain(rec, oid, FakeRpc(txs={}), PAY)
        self.assertFalse(ok)
        self.assertIn("not found", err)

        rec_no_tx = paid(oid, "wallet_report", "a@b.com", tx="", matched_by="memo")
        ok, err = confirm_on_chain(rec_no_tx, oid, FakeRpc(txs={}), PAY)
        self.assertFalse(ok)

        failed = memo_tx(oid, failed=True)
        ok, err = confirm_on_chain(rec, oid, FakeRpc(txs={sig: failed}), PAY)
        self.assertFalse(ok)
        self.assertIn("failed", err)

        ok, err = confirm_on_chain(rec, oid, FakeRpc(txs={sig: memo_tx(oid)}), PAY)
        self.assertEqual((ok, err), (True, None))

    def test_memo_v1_program_id_is_accepted(self):
        oid, sig = "SWP-ABCDEF12", "SIG1"
        rec = paid(oid, "wallet_report", "a@b.com", tx=sig, matched_by="memo")
        rpc = FakeRpc(txs={sig: memo_tx(oid, program_id=MEMO_PROGRAM_V1)})
        self.assertEqual(confirm_on_chain(rec, oid, rpc, PAY), (True, None))


class TestRequireAndFulfil(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.st = Store(self.d)
        os.makedirs(self.d, exist_ok=True)

    def write(self, *rows):
        data = {r["memo"] if r.get("memo") and r["memo"].startswith("SWP-") else r["_id"]: 
                {k: v for k, v in r.items() if k != "_id"} for r in rows}
        # keys should be order ids
        data = {}
        for r in rows:
            oid = r.get("_id") or r.get("memo") or r.get("order_id")
            data[oid] = {k: v for k, v in r.items() if k != "_id"}
        with open(self.st.paid_path, "w") as fh:
            json.dump(data, fh)

    def test_json_paid_without_confirm_is_refused(self):
        oid = "SWP-ABCDEF12"
        self.write(paid(oid, "wallet_report", "a@b.com", tx="NOPE"))
        rec, err = require_verified_payment(oid, "a@b.com", state_dir=self.d,
                                            confirm=lambda r: (False, "verifier rejected"))
        self.assertIsNone(rec)
        self.assertIn("verifier rejected", err)

    def test_unpaid_and_order_id_only_refused(self):
        oid = "SWP-ABCDEF12"
        rec, err = require_verified_payment(oid, "a@b.com", state_dir=self.d, confirm=OK)
        self.assertIsNone(rec)
        self.write(paid(oid, "wallet_report", "a@b.com"))
        rec, err = require_verified_payment(oid, "", state_dir=self.d, confirm=OK)
        self.assertIsNone(rec)
        self.assertTrue(err)

    def test_fulfil_report_requires_verified_payment_and_email(self):
        oid = "SWP-ABCDEF12"
        out = tempfile.mkdtemp()
        o = {"order_id": oid, "product": "wallet_report", "target": W}
        # no paid record
        self.assertEqual(fulfil.fulfil_order({**o, "email": "a@b.com"}, out, state_dir=self.d, confirm=OK)["status"], "error")
        self.write(paid(oid, "wallet_report", "a@b.com"))
        # wrong email
        r = fulfil.fulfil_order({**o, "email": "eve@example.com"}, out, state_dir=self.d, confirm=OK)
        self.assertEqual(r["status"], "error")
        self.assertIn("does not match", r["error"])
        # no email
        r = fulfil.fulfil_order(o, out, state_dir=self.d, confirm=OK)
        self.assertEqual(r["status"], "error")
        # good
        def fake_generate(kind, target, dest, rpc=None):
            os.makedirs(dest, exist_ok=True)
            return {"paths": {"md": dest + "/r.md", "html": dest + "/r.html"}, "report": {"generated": "now"}}
        with mock.patch.object(fulfil, "generate", fake_generate):
            r1 = fulfil.fulfil_order({**o, "email": "a@b.com"}, out, state_dir=self.d, confirm=OK)
            r2 = fulfil.fulfil_order({**o, "email": "a@b.com"}, out, state_dir=self.d, confirm=OK)
        self.assertEqual(r1["status"], "ok")
        self.assertEqual(r1, r2)
        # cached result is still withheld from the wrong email / order-id-only
        r = fulfil.fulfil_order({**o, "email": "eve@example.com"}, out, state_dir=self.d, confirm=OK)
        self.assertEqual(r["status"], "error")
        r = fulfil.fulfil_order(o, out, state_dir=self.d, confirm=OK)
        self.assertEqual(r["status"], "error")

    def test_activate_requires_matching_email_and_proof(self):
        oid = "SWP-ALERT001"
        self.write(paid(oid, "alerts_30d", "buyer@example.com"))
        ok, r = self.st.activate(oid, "eve@example.com", confirm=OK)
        self.assertFalse(ok)
        ok, r = self.st.activate(oid, "buyer@example.com", confirm=OK)
        self.assertTrue(ok)
        self.assertEqual(r["status"], "activated")
        # wrong email cannot collect access on a repeat either
        ok, r = self.st.activate(oid, "eve@example.com", confirm=OK)
        self.assertFalse(ok)
        ok, r = self.st.activate(oid, "buyer@example.com", confirm=OK)
        self.assertTrue(ok)
        self.assertEqual(r["status"], "already_activated")
        self.assertIsNone(r.get("feed_token"))
        self.assertIsNone(r.get("webhook_secret"))

    def test_on_chain_confirm_used_by_default(self):
        oid, sig = "SWP-ABCDEF12", "CHAIN1"
        self.write(paid(oid, "wallet_report", "a@b.com", tx=sig, matched_by="memo"))
        rpc = FakeRpc(txs={sig: memo_tx(oid)})
        rec, err = require_verified_payment(oid, "a@b.com", state_dir=self.d, rpc=rpc)
        self.assertIsNone(err)
        self.assertEqual(rec["tx"], sig)
        # blindly trusting json is not enough: missing tx on chain fails
        rec, err = require_verified_payment(oid, "a@b.com", state_dir=self.d, rpc=FakeRpc(txs={}))
        self.assertIsNone(rec)
        self.assertTrue(err)


if __name__ == "__main__":
    unittest.main()
