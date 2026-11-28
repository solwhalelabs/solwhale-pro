import json, os, unittest, urllib.error
from unittest import mock

from fakes import *
from solwhale_pro import prices, rpc as rpcmod, wallet, token, render


class TestRpc(unittest.TestCase):
    def test_pubkey(self):
        self.assertTrue(rpcmod.is_pubkey(W))
        self.assertTrue(rpcmod.is_pubkey(SYS))
        for bad in ("", "abc", W + "x", "0" * 44, None, 123, "O" * 44, "1" * 33):
            self.assertFalse(rpcmod.is_pubkey(bad))

    def test_url_never_leaks(self):
        secret = "https://mainnet.example.org/?api-" + "key=SECRETKEY123"
        r = rpcmod.Rpc(url=secret, retries=2)
        self.assertNotIn("SECRETKEY123", repr(r))
        self.assertNotIn("SECRETKEY123", r.label)
        err = urllib.error.HTTPError(secret, 500, "boom", {}, None)
        with mock.patch("urllib.request.urlopen", side_effect=err), mock.patch("time.sleep"):
            with self.assertRaises(rpcmod.RpcError) as cm:
                r.call("getSlot")
        self.assertNotIn("SECRETKEY123", str(cm.exception))
        self.assertNotIn("api-key", str(cm.exception))

    def test_transaction_requests_finalized(self):
        r = rpcmod.Rpc(url="https://example.invalid", retries=1)
        with mock.patch.object(r, "call", return_value=None) as call:
            r.transaction("Sig111111111111111111111111111111111111111111111111111111111111111")
        args, _kw = call.call_args
        self.assertEqual(args[0], "getTransaction")
        opts = args[1][1]
        self.assertEqual(opts["commitment"], "finalized")
        self.assertEqual(opts["encoding"], "jsonParsed")

    def test_public_endpoint_is_throttled(self):
        self.assertLessEqual(rpcmod.Rpc(url="https://" + rpcmod.PUBLIC_RPC_HOST, max_rps=50).max_rps, 2.0)

    def test_no_default_endpoint(self):
        self.assertFalse(hasattr(rpcmod, "PUBLIC_RPC"))
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("SOLANA_RPC_URL", None)
            for bad in (None, "", "   "):
                with self.assertRaises(rpcmod.RpcError):
                    rpcmod.Rpc(url=bad) if bad is not None else rpcmod.Rpc()

    def test_env_url_is_used_and_validated(self):
        with mock.patch.dict(os.environ, {"SOLANA_RPC_URL": "https://rpc.example.org/x"}):
            self.assertEqual(rpcmod.Rpc()._url, "https://rpc.example.org/x")
        with mock.patch.dict(os.environ, {"SOLANA_RPC_URL": "http://rpc.example.org"}):
            with self.assertRaises(rpcmod.RpcError):
                rpcmod.Rpc()
        with mock.patch.dict(os.environ, {"SOLANA_RPC_URL": ""}):
            with self.assertRaises(rpcmod.RpcError):
                rpcmod.Rpc()

    def test_rejects_non_https_except_loopback(self):
        secret = "KEYSECRET987"
        for bad in ("http://rpc.example.org/?k=" + secret, "ftp://rpc.example.org/" + secret,
                    "rpc.example.org/" + secret, "https:///" + secret, "file:///" + secret):
            with self.assertRaises(rpcmod.RpcError) as cm:
                rpcmod.Rpc(url=bad)
            self.assertNotIn(secret, str(cm.exception))
        for ok in ("http://127.0.0.1:8899", "http://localhost:8899", "http://[::1]:8899", "https://rpc.example.org"):
            self.assertEqual(rpcmod.Rpc(url=" " + ok + " ")._url, ok)

    def test_keyed_flag_and_label(self):
        self.assertFalse(rpcmod.Rpc(url="https://" + rpcmod.PUBLIC_RPC_HOST).keyed)
        r = rpcmod.Rpc(url="https://rpc.example.org/?api-" + "key=SECRETKEY123")
        self.assertTrue(r.keyed)
        self.assertNotIn("SECRETKEY123", repr(r) + r.label)


class TestPrices(unittest.TestCase):
    def test_sol_from_reserves(self):
        self.assertAlmostEqual(prices.sol_usd_from_reserves(1000, 70000), 70.0)
        self.assertIsNone(prices.sol_usd_from_reserves(0, 5))
        self.assertIsNone(prices.sol_usd_from_reserves(5, None))

    def test_onchain_mode_prices_only_sol_and_stables(self):
        bal = {prices.SOL_VAULT: "1000", prices.USDC_VAULT: "71000"}
        rpc = FakeRpc(calls={"getTokenAccountBalance": lambda p: {"value": {"uiAmountString": bal[p[0]]}}})
        pr = prices.Pricer(rpc, mode="onchain")
        self.assertAlmostEqual(pr.usd(prices.WSOL), 71.0)
        self.assertEqual(pr.usd(USDC), 1.0)
        self.assertIsNone(pr.usd(TOK))          # unpriced, never invented
        self.assertTrue(any("peg" in n for n in pr.notes()))

    def test_bad_mode(self):
        with self.assertRaises(ValueError):
            prices.Pricer(FakeRpc(), mode="jupiter")

    def test_no_jupiter_or_gecko_price_api_in_code(self):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        for d, _, fs in os.walk(os.path.join(root, "solwhale_pro")):
            for f in fs:
                if f.endswith(".py"):
                    with open(os.path.join(d, f)) as fh:
                        src = fh.read()
                    self.assertNotIn("lite-api.jup.ag", src)
                    self.assertNotIn("price/v3", src)
                    if f != "token.py":   # GeckoTerminal only as an explicit operator-only fallback in token.py
                        self.assertNotIn("geckoterminal.com/api", src)


class TestWalletParse(unittest.TestCase):
    def test_sol_transfer_in(self):
        t = tx("S1", 1000, [10_000_000_000, 5_000_000_000], [8_000_000_000, 7_000_000_000 - 5000 + 5000],
               [CP, W], fee=5000)
        # W is not fee payer here: delta = +2 SOL exactly
        p = wallet.parse_tx(t, W)
        self.assertAlmostEqual(p["sol_delta"], 2.0)
        self.assertEqual(p["cps"][0]["cp"], CP)
        self.assertEqual(p["cps"][0]["dir"], "in")

    def test_fee_excluded_for_payer(self):
        t = tx("S2", 1000, [5_000_000_000, 0], [4_000_000_000 - 5000, 1_000_000_000], [W, CP], fee=5000)
        p = wallet.parse_tx(t, W)
        self.assertAlmostEqual(p["sol_delta"], -1.0)
        self.assertAlmostEqual(p["fee_sol"], 0.000005)

    def test_token_delta_and_cp(self):
        t = tx("S3", 1000, [1, 1], [1, 1], [W, CP], pre_tok=[tb(W, USDC, 100), tb(CP, USDC, 50)],
               post_tok=[tb(W, USDC, 40), tb(CP, USDC, 110)])
        p = wallet.parse_tx(t, W)
        self.assertAlmostEqual(p["tok"][USDC], -60)
        self.assertEqual(p["cps"][-1]["cp"], CP)

    def test_unrelated_tx_ignored(self):
        self.assertIsNone(wallet.parse_tx(tx("S4", 1, [1], [1], [CP]), W))
        self.assertIsNone(wallet.parse_tx(None, W))

    def _trade(self, sig, t, tokq, usd):
        pre = [tb(W, TOK, 0), tb(W, USDC, 1000, 2)]
        return {"sig": sig, "time": t, "ok": True, "sol_delta": 0.0, "tok": {TOK: tokq, USDC: usd}, "cps": [], "programs": []}

    def test_realized_pnl_average_cost(self):
        trades = [self._trade("a", 1, 100, -100), self._trade("b", 2, 100, -300),   # avg cost 2.0
                  self._trade("c", 3, -50, 150)]                                     # sell 50 @3 -> +50
        r = wallet.realized_pnl(trades)["positions"][TOK]
        self.assertAlmostEqual(r["realized"], 50.0)
        self.assertAlmostEqual(r["qty"], 150)
        self.assertEqual(r["unmatched_sold_qty"], 0)

    def test_realized_pnl_no_basis_not_invented(self):
        r = wallet.realized_pnl([self._trade("x", 1, -10, 50)])["positions"][TOK]
        self.assertEqual(r["realized"], 0.0)
        self.assertEqual(r["unmatched_sold_qty"], 10)

    def test_swap_against_sol_is_skipped(self):
        t = {"sig": "z", "time": 1, "ok": True, "sol_delta": -1.0, "tok": {TOK: 5}, "cps": [], "programs": []}
        res = wallet.realized_pnl([t])
        self.assertEqual(res["positions"], {})
        self.assertEqual(res["skipped_swaps"], 1)

    def test_full_report_and_render(self):
        txs = {"S1": tx("S1", 1_700_000_000, [30_000_000_000, 5_000_000_000], [10_000_000_000, 25_000_000_000], [CP, W])}
        rpc = FakeRpc(accounts={W: {"owner": SYS, "executable": False}}, calls={"getBalance": {"value": 1_500_000_000}},
                      sigs={W: [{"signature": "S1"}]}, txs=txs,
                      tas=[{"account": {"data": {"parsed": {"info": {"mint": USDC, "tokenAmount": {"uiAmountString": "25.5"}}}}}}])
        rep = wallet.build_wallet_report(W, rpc=rpc, pricer=FakePricer(100.0))
        self.assertEqual(rep["kind"], "plain system wallet")
        self.assertAlmostEqual(rep["priced_total"], 150 + 25.5)
        self.assertEqual(len(rep["moves"]), 1)
        md, html = render.render("wallet", rep)
        self.assertIn("NOT profit", md)
        self.assertIn("complete history", md)
        self.assertIn("<table>", html)

    def test_invalid_wallet(self):
        with self.assertRaises(ValueError):
            wallet.build_wallet_report("nope", rpc=FakeRpc(), pricer=FakePricer())


class TestToken(unittest.TestCase):
    def test_on_curve(self):
        self.assertTrue(token.on_curve(W))
        self.assertFalse(token.on_curve(CP))   # Raydium authority is a PDA

    def mint_acct(self, mauth=None, fauth=None, exts=None, prog=rpcmod.TOKEN_PROGRAM):
        info = {"decimals": 6, "supply": "1000000000", "mintAuthority": mauth, "freezeAuthority": fauth, "isInitialized": True}
        if exts:
            info["extensions"] = [{"extension": k, "state": v} for k, v in exts.items()]
        return {"owner": prog, "data": {"parsed": {"type": "mint", "info": info}}}

    def test_parse_mint(self):
        m = token.parse_mint(self.mint_acct(mauth=W, exts={"permanentDelegate": {}}, prog=rpcmod.TOKEN_2022_PROGRAM))
        self.assertEqual(m["program"], "Token-2022")
        self.assertEqual(m["mint_authority"], W)
        self.assertFalse(token.parse_mint({"owner": SYS, "data": ["", "base64"]})["is_mint"])
        self.assertIsNone(token.parse_mint(None))

    def test_concentration(self):
        h = [{"owner": "A", "raw": 400, "program_controlled": False}, {"owner": "B", "raw": 300, "program_controlled": True},
             {"owner": "C", "raw": 100, "program_controlled": False}, {"owner": "A", "raw": 100, "program_controlled": False}]
        c = token.concentration(h, 1000)
        self.assertAlmostEqual(c["top1"], 50.0)
        self.assertAlmostEqual(c["w_top1"], 50.0)
        self.assertAlmostEqual(c["w_top10"], 60.0)
        self.assertAlmostEqual(c["top_all"], 90.0)

    def flags(self, mi, conc=None, dex=None, age=None, moves=()):
        return {f["code"]: f["level"] for f in token.make_flags(token.parse_mint(mi), conc, dex, age, list(moves))}

    def test_flags_rug_like(self):
        conc = token.concentration([{"owner": "A", "raw": 600, "program_controlled": False}], 1000)
        market = {"pools": 1, "total_liq": 2000, "fdv": 1e6}
        f = self.flags(self.mint_acct(mauth=W, fauth=W), conc, market, age=0.1)
        for code, lvl in (("MINT_AUTHORITY_ACTIVE", "HIGH"), ("FREEZE_AUTHORITY_ACTIVE", "MED"), ("CONCENTRATION_HIGH", "HIGH"),
                          ("WHALE_TOP1", "HIGH"), ("LIQUIDITY_VERY_LOW", "HIGH"), ("VERY_NEW", "HIGH"), ("LIQ_VS_FDV", "MED")):
            self.assertEqual(f.get(code), lvl, code)

    def test_flags_clean_still_not_a_verdict(self):
        market = {"pools": 2, "total_liq": 5_000_000, "fdv": 1e8}
        f = self.flags(self.mint_acct(), None, market, age=400)
        self.assertEqual(f["MINT_AUTHORITY_RENOUNCED"], "INFO")
        self.assertFalse([c for c, l in f.items() if l in ("HIGH", "MED")])

    def test_no_market_and_not_a_mint(self):
        self.assertEqual(self.flags(self.mint_acct(), None, {"pools": 0})["NO_MARKET"], "HIGH")
        self.assertEqual(self.flags({"owner": SYS, "data": ["", "base64"]})["NOT_A_MINT"], "HIGH")

    def test_token2022_risky_ext(self):
        f = self.flags(self.mint_acct(exts={"transferHook": {}, "transferFeeConfig": {"newerTransferFee": {"transferFeeBasisPoints": 500}}},
                                      prog=rpcmod.TOKEN_2022_PROGRAM))
        self.assertEqual(f["EXT_TRANSFERHOOK"], "HIGH")
        self.assertEqual(f["TRANSFER_FEE"], "MED")

    def test_parse_dex(self):
        pairs = [{"baseToken": {"address": TOK, "name": "T", "symbol": "T"}, "quoteToken": {"address": USDC, "symbol": "USDC"},
                  "liquidity": {"usd": 10}, "pairCreatedAt": 5}, {"baseToken": {"address": TOK, "name": "T", "symbol": "T"},
                  "quoteToken": {"address": "So1", "symbol": "SOL"}, "liquidity": {"usd": 90}, "pairCreatedAt": 3, "dexId": "orca"},
                 {"baseToken": {"address": "zzz"}, "quoteToken": {"address": "yyy"}, "liquidity": {"usd": 1e9}}]
        d = token.parse_dex(pairs, TOK)
        self.assertEqual(d["pairs"], 2)
        self.assertEqual(d["total_liq"], 100)
        self.assertEqual(d["top_dex"], "orca")
        self.assertEqual(d["oldest_pair_ms"], 3)
        self.assertEqual(token.parse_dex([], TOK)["pairs"], 0)

    def _token_rpc(self, extra_accounts=None, program_accounts=None):
        TA = "TokenAcct1111111111111111111111111111111111"
        accts = {TOK: self.mint_acct()}
        if extra_accounts:
            accts.update(extra_accounts)
        rpc = FakeRpc(accounts=accts,
                      calls={"getTokenLargestAccounts": {"value": [{"address": TA, "amount": "250000000"}]}},
                      program_accounts=program_accounts or [])
        real_multi = rpc.multiple_accounts

        def multi(addrs):
            if list(addrs) == [TA]:
                return [{"data": {"parsed": {"info": {"owner": W}}}}]
            out = real_multi(addrs)
            # program-owned check for holder owners: SYS owner => wallet
            return [o if o is not None else {"owner": SYS} for o in out]
        rpc.multiple_accounts = multi
        return rpc

    def test_full_token_report(self):
        rpc = self._token_rpc()
        with mock.patch.object(token, "fetch_dex", side_effect=AssertionError("sold path must not call DexScreener")):
            rep = token.build_token_report(TOK, rpc=rpc)
        self.assertFalse(rep["dex_enabled"])
        self.assertIsNone(rep["dex"])
        self.assertEqual(rep["market"]["pools"], 0)
        self.assertAlmostEqual(rep["conc"]["top1"], 25.0)
        codes = {f["code"] for f in rep["flags"]}
        self.assertIn("NO_MARKET", codes)
        self.assertNotIn("LIQUIDITY_OMITTED", codes)
        md, html = render.render("token", rep)
        self.assertIn("NOT a safety rating", md)
        self.assertIn("What was NOT checked", md)
        self.assertIn("on-chain pool reserves", md)
        self.assertNotIn("safe to buy", md.lower())
        self.assertNotIn("DexScreener", md)
        self.assertNotIn("DexScreener", html)

    def test_onchain_market_price_and_liquidity(self):
        import base64
        from solwhale_pro.rpc import b58encode, b58decode
        from solwhale_pro.prices import parse_raydium_v4, RAYDIUM_V4_SIZE, OFF_BASE_VAULT, OFF_QUOTE_VAULT, OFF_BASE_MINT, OFF_QUOTE_MINT

        def pk(tag):
            return b58encode((tag.encode() + b"\0" * 32)[:32])

        pool, base_v, quote_v = pk("POOL"), pk("BASEV"), pk("QUOTEV")
        raw = bytearray(RAYDIUM_V4_SIZE)
        raw[OFF_BASE_VAULT:OFF_QUOTE_VAULT] = b58decode(base_v)
        raw[OFF_QUOTE_VAULT:OFF_BASE_MINT] = b58decode(quote_v)
        raw[OFF_BASE_MINT:OFF_QUOTE_MINT] = b58decode(TOK)
        raw[OFF_QUOTE_MINT:OFF_QUOTE_MINT + 32] = b58decode(USDC)
        parsed = parse_raydium_v4(pool, bytes(raw))
        self.assertEqual(parsed["base_mint"], TOK)
        self.assertEqual(parsed["quote_mint"], USDC)
        self.assertEqual(parsed["base_vault"], base_v)

        def tok_acct(mint, ui):
            return {"data": {"parsed": {"info": {"mint": mint, "tokenAmount": {"uiAmountString": str(ui)}}}}}

        gpa = [{"pubkey": pool, "account": {"data": [base64.b64encode(bytes(raw)).decode(), "base64"]}}]
        rpc = self._token_rpc(extra_accounts={base_v: tok_acct(TOK, 2_000), quote_v: tok_acct(USDC, 8_000)},
                              program_accounts=gpa)
        with mock.patch.object(token, "fetch_dex", side_effect=AssertionError("sold path must not call DexScreener")):
            rep = token.build_token_report(TOK, rpc=rpc)
        # 2000 TOK + 8000 USDC => price $4, liq $16,000; supply 1000 * $4 = FDV $4,000
        m = rep["market"]
        self.assertEqual(m["pools"], 1)
        self.assertAlmostEqual(m["price"], 4.0)
        self.assertAlmostEqual(m["total_liq"], 16_000.0)
        self.assertAlmostEqual(m["fdv"], 4_000.0)
        self.assertEqual(m["quote"], "USDC")
        codes = {f["code"]: f["level"] for f in rep["flags"]}
        self.assertEqual(codes.get("LIQUIDITY_LOW"), "MED")  # 16k < 50k
        self.assertNotIn("NO_MARKET", codes)
        md, html = render.render("token", rep)
        self.assertIn("on-chain pool reserves", md)
        self.assertIn("16,000", md.replace(",", ",") and md)  # formatted usd
        self.assertIn("Spot price", md)
        self.assertIn("Fully diluted value", md)
        self.assertNotIn("24h volume", md)
        self.assertNotIn("DexScreener", md)
        self.assertNotIn("DexScreener", html)


    def test_sold_path_cannot_enable_dexscreener_or_gecko(self):
        """INCLUDE_DEXSCREENER=1 and PRICE_MODE=dexscreener must not pull third-party prices into a paid report."""
        rpc = self._token_rpc()
        calls = []

        def fake_open(req, timeout=None):
            calls.append(getattr(req, "full_url", None) or getattr(req, "get_full_url", lambda: str(req))())
            raise AssertionError("sold path must not open a URL: %s" % calls[-1])

        env = {"INCLUDE_DEXSCREENER": "1", "PRICE_MODE": "dexscreener", "ALLOW_NONCOMMERCIAL_SOURCES": "1"}
        with mock.patch.dict(os.environ, env, clear=False):
            with self.assertRaises(ValueError):
                prices.Pricer(rpc, mode="dexscreener")
            with self.assertRaises(ValueError):
                prices.Pricer(rpc)  # env PRICE_MODE=dexscreener
            with self.assertRaises(RuntimeError):
                token.fetch_dex(TOK)
            with self.assertRaises(RuntimeError):
                token.fetch_gecko_operator_only(TOK)
            with mock.patch("urllib.request.urlopen", fake_open):
                # Pricer() raises before usd(); use onchain pricer under the same env by forcing mode
                # build_token_report must still succeed on-chain and must not hit those APIs
                with mock.patch.dict(os.environ, {"PRICE_MODE": "onchain", "INCLUDE_DEXSCREENER": "1",
                                                  "ALLOW_NONCOMMERCIAL_SOURCES": "1"}):
                    rep = token.build_token_report(TOK, rpc=rpc)
            self.assertFalse(rep.get("dex_enabled"))
            self.assertIsNone(rep.get("dex"))
            self.assertEqual(calls, [])
            md, html = render.render("token", rep)
            self.assertNotIn("DexScreener", md)
            self.assertNotIn("GeckoTerminal", md)
            self.assertNotIn("DexScreener", html)

    def test_pricer_dex_price_raises(self):
        pr = prices.Pricer(FakeRpc(), mode="onchain")
        with self.assertRaises(RuntimeError):
            pr._dex_price(TOK)


class TestRender(unittest.TestCase):

    def test_html_escapes(self):
        doc = [("h1", "<script>alert(1)</script>"), ("p", "a<b"), ("table", ["h"], [[("link", "<img src=x>", 'http://x/"onclick=1')]]),
               ("flags", [{"level": "HIGH", "code": "X", "text": "<b>bad</b>"}])]
        h = render.to_html(doc, "t<")
        self.assertNotIn("<script>", h)
        self.assertNotIn("<img", h)
        self.assertNotIn('"onclick=1', h)
        self.assertIn("&lt;script&gt;", h)

    def test_md_pipe_safe(self):
        md = render.to_markdown([("table", ["a", "b"], [["x|y", ("link", "t|u", "http://z")]])])
        self.assertEqual(md.splitlines()[2].count("|"), 3)


if __name__ == "__main__":
    unittest.main()
