import hmac, json, os, tempfile, time, unittest, urllib.error
from unittest import mock

from fakes import W, OTHER, USDC
from solwhale_pro import config, deliver, fulfil, store
from solwhale_pro.deliver import WebhookSender, compose_digest, render_rss, sign_payload, verify_signature, write_feeds


def ev(usd=60000, symbol="USDC", sig="SIG1", t=1_700_000_000):
    return {"usd": usd, "amount": usd if symbol == "USDC" else 10, "symbol": symbol,
            "mint": USDC, "from": W, "to": OTHER, "signature": sig, "slot": 1, "time": t, "programs": ["System"]}


class TestRSS(unittest.TestCase):
    def test_paid_vs_teaser(self):
        e = ev()
        paid = render_rss("paid", "http://x", [e], paid=True)
        tease = render_rss("teaser", "http://x", [e], paid=False)
        self.assertIn("~$", paid)
        self.assertIn(W[:4], paid)
        self.assertIn("solscan.io/tx/SIG1", paid)
        self.assertNotIn("$60,000", tease)
        self.assertNotIn(W, tease)
        self.assertIn("Sampled large USDC", tease)
        self.assertIn("&amp;" if False else "<?xml", paid)
        # XML-escape
        e2 = ev(); e2["symbol"] = "A&B"
        self.assertIn("A&amp;B", render_rss("t", "http://x", [e2], paid=True))

    def test_write_public_and_subscriber_feeds(self):
        d = tempfile.mkdtemp()
        st = store.Store(os.path.join(d, "state"))
        st.put("s1", {**store._blank(), "alerts_until": time.time() + 1000, "min_usd": 50000,
                      "feed_token": "tokAAA", "email": "a@b.com"})
        st.put("s2", {**store._blank(), "alerts_until": time.time() + 1000, "min_usd": 90000,
                      "feed_token": "tokBBB", "email": "c@d.com"})
        paths = write_feeds([ev(60000), ev(20000, sig="SIG2")], st, os.path.join(d, "feeds"))
        self.assertTrue(os.path.isfile(paths["public"]))
        with open(paths["public"]) as fh:
            pub = fh.read()
        self.assertNotIn("$60,000", pub)
        self.assertIn("tokAAA", paths["s1"])
        with open(paths["s1"]) as fh:
            self.assertIn("$60,000", fh.read())
        with open(paths["s2"]) as fh:
            self.assertNotIn("$60,000", fh.read())  # below 90k threshold


class TestWebhook(unittest.TestCase):
    def test_sign_and_verify(self):
        body = '{"e":1}'
        ts = "1700000000"
        sig = sign_payload("s3cret", body, ts)
        self.assertTrue(sig.startswith("sha256="))
        self.assertTrue(verify_signature("s3cret", body, ts, sig, now=1_700_000_000))
        self.assertFalse(verify_signature("wrong", body, ts, sig, now=1_700_000_000))
        self.assertFalse(verify_signature("s3cret", body, ts, sig, now=1_700_000_000 + 400))  # stale
        self.assertFalse(verify_signature("s3cret", body, ts, "sha256=00", now=1_700_000_000))

    def test_dry_run_no_network_and_no_secret_leak(self):
        out = []
        w = WebhookSender(dry_run=True, out=out.append)
        with mock.patch("urllib.request.urlopen", side_effect=AssertionError("no network")):
            r = w.send("https://hooks.example.com/path?token=SUPERSECRET", "hook-secret-value", ev())
        self.assertTrue(r["ok"] and r["dry_run"])
        text = " ".join(out)
        self.assertIn("hooks.example.com", text)
        self.assertNotIn("SUPERSECRET", text)
        self.assertNotIn("hook-secret-value", text)
        self.assertIn("<redacted>", text)

    def test_rejects_non_https(self):
        w = WebhookSender(dry_run=True, out=lambda *_: None)
        self.assertFalse(w.send("http://evil.example.com/x", "s", ev())["ok"])
        self.assertTrue(w.send("http://127.0.0.1:9/x", "s", ev())["ok"])

    def test_live_error_does_not_include_url_or_secret(self):
        w = WebhookSender(dry_run=False, out=lambda *_: None)
        err = urllib.error.HTTPError("https://hooks.example.com/SECRETPATH", 500, "boom", {}, None)
        with mock.patch("urllib.request.urlopen", side_effect=err):
            r = w.send("https://hooks.example.com/SECRETPATH", "hook-secret-value", ev())
        self.assertFalse(r["ok"])
        self.assertNotIn("SECRETPATH", str(r))
        self.assertNotIn("hook-secret-value", str(r))


class TestDigest(unittest.TestCase):
    def test_compose_and_write(self):
        d = compose_digest("buyer@example.com", [ev(60000), ev(1000)], min_usd=50000, now=1_700_000_000)
        self.assertEqual(d["to"], "buyer@example.com")
        self.assertIn("1 sampled", d["subject"])
        self.assertIn("~$60,000", d["text"])
        self.assertNotIn("SIG of the 1000", d["text"])
        self.assertIn("Not financial advice", d["text"])
        path = os.path.join(tempfile.mkdtemp(), "d.eml")
        deliver.write_digest(d, path)
        with open(path) as fh:
            body = fh.read()
        self.assertTrue(body.startswith("To: buyer@example.com"))
        self.assertIn("Not financial advice", body)


OK_CONFIRM = lambda rec: (True, None)


def _paid(oid, product, email, tx=None, **kw):
    rec = {"product": product, "status": "paid", "tx": tx or ("SIG-" + oid),
           "email": email, "matched_by": "memo", "memo": oid,
           "pay_to": config.approved_pay_to(), "asset": "USDC"}
    rec.update(kw)
    return rec


class TestActivate(unittest.TestCase):

    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.st = store.Store(self.d)
        os.makedirs(self.d, exist_ok=True)
        with open(self.st.paid_path, "w") as fh:
            json.dump({
                "SWP-ALERT001": _paid("SWP-ALERT001", "alerts_30d", "a@b.com", tx="sig", amount="9.00"),
                "SWP-BNDL0001": _paid("SWP-BNDL0001", "bundle_5", "a@b.com", tx="sig2"),
                "SWP-PEND0001": {"product": "alerts_30d", "status": "pending", "email": "a@b.com"},
            }, fh)

    def test_activate_alerts_and_idempotent(self):
        ok, r = self.st.activate("SWP-ALERT001", "A@B.com", confirm=OK_CONFIRM)
        self.assertTrue(ok)
        self.assertEqual(r["status"], "activated")
        self.assertIsNone(r.get("feed_token"))
        self.assertIsNone(r.get("webhook_secret"))
        rec = self.st.get(r["subscriber_id"])
        self.assertFalse(rec.get("feed_token"))
        self.assertFalse(rec.get("webhook_secret"))
        self.assertFalse(rec.get("webhook_url"))
        self.assertGreater(r["alerts_until"], time.time())
        ok2, r2 = self.st.activate("SWP-ALERT001", "a@b.com", confirm=OK_CONFIRM)
        self.assertTrue(ok2)
        self.assertEqual(r2["status"], "already_activated")
        self.assertIsNone(r2.get("feed_token"))
        self.assertIsNone(r2.get("webhook_secret"))
        self.assertEqual(len(self.st.alert_subscribers()), 1)

    def test_rejects_bad_email_and_unpaid(self):
        self.assertFalse(self.st.activate("SWP-ALERT001", "not-an-email", confirm=OK_CONFIRM)[0])
        self.assertFalse(self.st.activate("SWP-PEND0001", "a@b.com", confirm=OK_CONFIRM)[0])
        self.assertFalse(self.st.activate("nope", "a@b.com", confirm=OK_CONFIRM)[0])

    def test_same_email_stacks_credits(self):
        self.st.activate("SWP-ALERT001", "a@b.com", confirm=OK_CONFIRM)
        ok, r = self.st.activate("SWP-BNDL0001", "a@b.com", confirm=OK_CONFIRM)
        self.assertTrue(ok)
        self.assertEqual(r["credits"], 5)
        self.assertEqual(r["subscriber_id"], self.st.find_by_email("a@b.com")[0])

    def test_fulfil_access_roundtrip(self):
        r = fulfil.fulfil_order({"order_id": "SWP-ALERT001", "product": "alerts_30d",
                                 "email": "a@b.com"},
                                state_dir=self.d, confirm=OK_CONFIRM)
        self.assertEqual(r["status"], "ok")
        self.assertNotIn("feed_token", r)
        self.assertNotIn("webhook_secret", r)
        rec = self.st.get(r["subscriber_id"])
        self.assertFalse(rec.get("feed_token"))
        self.assertFalse(rec.get("webhook_secret"))
        # unpaid / bad product still error
        self.assertEqual(fulfil.fulfil_order({"order_id": "SWP-PEND0001", "product": "alerts_30d",
                                              "email": "a@b.com"}, state_dir=self.d, confirm=OK_CONFIRM)["status"], "error")

    def test_deliver_events_writes_digest_only_at_launch(self):
        self.st.activate("SWP-ALERT001", "a@b.com", confirm=OK_CONFIRM)
        out = []
        feeds, digests = os.path.join(self.d, "feeds"), os.path.join(self.d, "digests")
        res = deliver.deliver_events([ev(60000)], self.st, feeds, digests,
                                     webhook_sender=WebhookSender(dry_run=True, out=out.append),
                                     out=out.append)
        self.assertEqual(res["feeds"], {})
        self.assertFalse(os.path.isdir(feeds) and os.listdir(feeds))
        self.assertTrue(list(res["digests"].values()) and os.path.isfile(list(res["digests"].values())[0]))
        self.assertEqual(res["webhooks"], [])
        self.assertTrue(any("email digest" in x for x in out))



    def test_activate_and_fulfil_refuse_webhook_url(self):
        ok, r = self.st.activate("SWP-ALERT001", "a@b.com",
                                 webhook_url="https://hooks.example.com/h", confirm=OK_CONFIRM)
        self.assertFalse(ok)
        self.assertIn("not offered", r["error"])
        recs = store._load(self.st.subs_path)
        self.assertEqual(recs, {})
        r = fulfil.fulfil_order({"order_id": "SWP-ALERT001", "product": "alerts_30d",
                                 "email": "a@b.com", "webhook_url": "https://hooks.example.com/h"},
                                state_dir=self.d, confirm=OK_CONFIRM)
        self.assertEqual(r["status"], "error")
        self.assertIn("not offered", r["error"])
        self.assertNotIn("feed_token", r)
        self.assertNotIn("webhook_secret", r)

    def test_env_cannot_enable_rss_or_webhooks(self):
        from solwhale_pro import config
        for env in ({"RSS_AND_WEBHOOKS_ENABLED": "1"}, {"ENABLE_RSS_AND_WEBHOOKS": "true"}):
            with mock.patch.dict(os.environ, env, clear=False):
                with self.assertRaises(ValueError) as ctx:
                    config.rss_and_webhooks_enabled()
                self.assertIn("cannot enable", str(ctx.exception))
                with self.assertRaises(ValueError):
                    self.st.activate("SWP-ALERT001", "a@b.com", confirm=OK_CONFIRM)
                with self.assertRaises(ValueError):
                    fulfil.fulfil_order({"order_id": "SWP-ALERT001", "product": "alerts_30d",
                                        "email": "a@b.com"}, state_dir=self.d, confirm=OK_CONFIRM)
                with self.assertRaises(ValueError):
                    deliver.deliver_events([ev(60000)], self.st, os.path.join(self.d, "feeds"),
                                           os.path.join(self.d, "digests"))


class TestLaunchCli(unittest.TestCase):
    def test_cli_rejects_webhook_options_and_send_webhooks(self):
        from contextlib import redirect_stderr, redirect_stdout
        import io
        from solwhale_pro.cli import main
        for argv in (
            ["activate", "--order-id", "SWP-ALERT001", "--email", "a@b.com",
             "--webhook", "https://hooks.example.com/h"],
            ["fulfil", "--order-id", "SWP-ALERT001", "--product", "alerts_30d",
             "--email", "a@b.com", "--webhook", "https://hooks.example.com/h"],
            ["alerts", "--send-webhooks"],
            ["alerts", "--deliver", "--send-webhooks"],
        ):
            out, err = io.StringIO(), io.StringIO()
            with redirect_stdout(out), redirect_stderr(err):
                with mock.patch("urllib.request.urlopen", side_effect=AssertionError("no network")):
                    rc = main(argv)
            self.assertEqual(rc, 2, argv)
            text = out.getvalue() + err.getvalue()
            self.assertIn("not offered", text.lower() + " " + text)
            self.assertTrue("webhook" in text.lower() or "send-webhooks" in text.lower(), text)

    def test_env_cannot_enable_cli_webhooks(self):
        from contextlib import redirect_stderr, redirect_stdout
        import io
        from solwhale_pro.cli import main
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.dict(os.environ, {"RSS_AND_WEBHOOKS_ENABLED": "1"}, clear=False):
            with redirect_stdout(out), redirect_stderr(err):
                rc = main(["alerts", "--send-webhooks"])
        self.assertEqual(rc, 2)
        self.assertIn("cannot enable", (out.getvalue() + err.getvalue()).lower())


if __name__ == "__main__":
    unittest.main()
