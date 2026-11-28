import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

W = "FHi3eoyhRtJLDMJwtzfHAr4cFWVyuaVZjvaBLH63kaSy"       # valid public pubkey used only as a fixture
OTHER = "DezXAZ8z7PnrnRJjz3wXBoRgixCa6xjnB7YaB1pPB263"
USDC = "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"
TOK = "JUPyiwrYJFskUPiHa7hkeR8VUtAeFoSYbKedZNsDvCN"
CP = "5Q544fKrFoe6tsEbD7S8EmxGTJYAKtTVhAW5Q5pge4j1"
SYS = "11111111111111111111111111111111"


def tb(owner, mint, amount, idx=1):
    return {"accountIndex": idx, "mint": mint, "owner": owner, "uiTokenAmount": {"uiAmountString": str(amount)}}


def tx(sig, t, pre, post, keys, pre_tok=(), post_tok=(), fee=5000, err=None, progs=(SYS,)):
    return {"blockTime": t, "slot": 1, "transaction": {"signatures": [sig], "message": {
        "accountKeys": [{"pubkey": k} for k in keys],
        "instructions": [{"programId": p} for p in progs]}},
        "meta": {"err": err, "fee": fee, "preBalances": list(pre), "postBalances": list(post),
                 "preTokenBalances": list(pre_tok), "postTokenBalances": list(post_tok)}}


class FakePricer:
    mode = "onchain"
    liq = {}

    def __init__(self, sol=100.0):
        self.sol = sol

    def sol_usd(self):
        return self.sol

    def usd(self, mint):
        if mint in ("So11111111111111111111111111111111111111112", "SOL"):
            return self.sol
        return 1.0 if mint == USDC else None

    def notes(self):
        return ["fake pricer"]


class FakeRpc:
    label = "fake rpc"
    calls = 0

    def __init__(self, **kw):
        self.d = kw

    def account(self, a):
        return self.d.get("accounts", {}).get(a)

    def call(self, m, p=None, soft=False):
        r = self.d.get("calls", {}).get(m)
        return r(p) if callable(r) else r

    def multiple_accounts(self, addrs):
        return [self.d.get("accounts", {}).get(a) for a in addrs]

    def signatures(self, a, limit=100, before=None):
        return self.d.get("sigs", {}).get(a, [])

    def transaction(self, s):
        return self.d.get("txs", {}).get(s)

    def token_accounts_by_owner(self, o, prog):
        return self.d.get("tas", []) if prog.startswith("Tokenkeg") else []

    def program_accounts(self, program, filters, encoding="base64"):
        r = self.d.get("program_accounts")
        if callable(r):
            return r(program, filters)
        return r or []
