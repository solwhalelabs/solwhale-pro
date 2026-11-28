"""Whale-movement alert detection. Re-uses the pure `extract()` from the sibling solwhale-watch package (imported,
never edited) and values events ONLY with on-chain SOL price + stablecoin peg (never Jupiter).

Coverage is a SAMPLE of recent finalized blocks, bounded by RPC credit budget (see README)."""
import importlib, json, os, sys, time

from .labels import short
from .prices import STABLES, WSOL, Pricer
from .rpc import Rpc

_WATCH_DIR = os.environ.get("SOLWHALE_WATCH_DIR") or os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))), "solwhale-watch")


def _whalewatch():
    if _WATCH_DIR not in sys.path:
        sys.path.append(_WATCH_DIR)
    return importlib.import_module("whalewatch")


def events_from_block(block, slot, pricer, min_usd, extract=None):
    """block: getBlock result (json encoding). Returns priced events >= min_usd, largest first."""
    extract = extract or _whalewatch().extract
    sp = pricer.sol_usd()
    floor = (min_usd / sp) * 0.95 if sp else 1e9   # SOL pre-filter (SOL amount); no SOL price => skip SOL events
    out = []
    for tx in block.get("transactions", []):
        try:
            sol, toks = extract(tx, slot, block.get("blockTime"), floor, {})
        except Exception:
            continue
        for e in sol + toks:
            px = pricer.usd(e["mint"])
            if px is None:
                continue
            e["usd"] = round(e["amount"] * px, 2)
            if e["usd"] >= min_usd:
                out.append(e)
    out.sort(key=lambda e: -e["usd"])
    return out


def format_alert(e):
    return (f"WHALE MOVE ~${e['usd']:,.0f}\n{e['amount']:,.2f} {e['symbol']}  {short(e['from'])} -> {short(e['to'])}\n"
            f"Programs: {', '.join(e.get('programs', []))}\nhttps://solscan.io/tx/{e['signature']}\n"
            "Heuristic transfer detection from sampled blocks; may be an internal move or swap leg. Not advice.")


class Watcher:
    def __init__(self, rpc=None, pricer=None, state_path="state/watch.json", max_slots=8):
        self.rpc = rpc or Rpc()
        self.pricer = pricer or Pricer(self.rpc, mode="onchain")
        self.state_path, self.max_slots = state_path, max_slots
        try:
            with open(state_path) as f:
                self.state = json.load(f)
        except (FileNotFoundError, ValueError):
            self.state = {"last_slot": None, "seen": []}

    def poll(self, min_usd):
        head = self.rpc.call("getSlot", [{"commitment": "finalized"}])
        last = self.state.get("last_slot")
        start = head - self.max_slots + 1 if last is None else max(last + 1, head - self.max_slots + 1)
        found = []
        for slot in range(head, start - 1, -1):
            blk = self.rpc.call("getBlock", [slot, {"encoding": "json", "maxSupportedTransactionVersion": 1,
                                                    "transactionDetails": "full", "rewards": False}], soft=True)
            if blk:
                for e in events_from_block(blk, slot, self.pricer, min_usd):
                    k = f"{e['signature']}:{e['mint']}"
                    if k not in self.state["seen"]:
                        self.state["seen"] = (self.state["seen"] + [k])[-500:]
                        found.append(e)
        self.state["last_slot"] = head
        os.makedirs(os.path.dirname(os.path.abspath(self.state_path)), exist_ok=True)
        with open(self.state_path, "w") as f:
            json.dump(self.state, f)
        return sorted(found, key=lambda e: -e["usd"])
