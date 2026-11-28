"""Paid-order checks for fulfilment and activation.

Never trust paid_orders.json on its own. fulfil_order and activate require:
  * a paid record whose delivery email matches the email captured at order time;
  * a verifier confirmation that the on-chain transaction (signature in `tx`)
    paid the allowlisted Sales address and was matched by Solana Pay reference
    or memo only — never by amount or unique cents.
"""
from . import config
from .rpc import Rpc
from .store import EMAIL_RE, ORDER_RE, PRODUCTS, Store, _load

# Official SPL Memo program IDs (both accepted):
#   v1  Memo1UhkJRfHyvLMcVucJwxXeuD728EqVDDwQDxFMNo
#   v3  MemoSq4gqABAXKb96qnH8TysNcWxMyWCqXgDLGmfcHr  (commonly called Memo v2 / current Memo)
# Sources (checked 28 Nov 2026):
#   https://docs.rs/spl-memo-interface/latest/src/spl_memo_interface/lib.rs.html
#     (pub mod v1 / pub mod v3 declare_id!)
#   https://github.com/solana-labs/explorer/blob/master/app/utils/programs.ts
#   https://github.com/solana-foundation/solana-go/blob/main/program_ids.go
# A nearby typo ending in 'Fauo' (instead of 'FMNo') is not a deployed program id.
MEMO_PROGRAMS = {
    "MemoSq4gqABAXKb96qnH8TysNcWxMyWCqXgDLGmfcHr",
    "Memo1UhkJRfHyvLMcVucJwxXeuD728EqVDDwQDxFMNo",
}


class PaymentNotVerified(ValueError):
    """The order is not a verified payment to the Sales address."""


def _norm_email(email):
    return (email or "").strip().lower()


def _keys(tx):
    msg = ((tx or {}).get("transaction") or {}).get("message") or {}
    out = []
    for k in msg.get("accountKeys") or []:
        out.append(k["pubkey"] if isinstance(k, dict) else k)
    return out


def _walk_ix(tx):
    msg = ((tx or {}).get("transaction") or {}).get("message") or {}
    ix = list(msg.get("instructions") or [])
    meta = (tx or {}).get("meta") or {}
    for inner in meta.get("innerInstructions") or []:
        ix.extend(inner.get("instructions") or [])
    return ix


def _memos(tx):
    found = []
    for ix in _walk_ix(tx):
        pid = ix.get("programId") or ix.get("program")
        parsed = ix.get("parsed")
        if pid in MEMO_PROGRAMS or ix.get("program") == "spl-memo":
            if isinstance(parsed, str):
                found.append(parsed)
            elif isinstance(parsed, dict):
                found.append(str(parsed.get("info") or parsed.get("memo") or parsed))
            else:
                found.append(str(ix))
        elif isinstance(parsed, str) and parsed.startswith("SWP-"):
            found.append(parsed)
    return found


def _pay_to_received(tx, pay_to):
    """True if pay_to's lamports or token balances increased (recipient, not merely present)."""
    keys = _keys(tx)
    meta = (tx or {}).get("meta") or {}
    if pay_to in keys:
        i = keys.index(pay_to)
        pre = (meta.get("preBalances") or [])
        post = (meta.get("postBalances") or [])
        if i < len(pre) and i < len(post) and post[i] > pre[i]:
            return True
    pre = {}
    for b in meta.get("preTokenBalances") or []:
        pre[(b.get("accountIndex"), b.get("mint"), (b.get("owner") or ""))] = float(
            ((b.get("uiTokenAmount") or {}).get("uiAmountString")) or (b.get("uiTokenAmount") or {}).get("uiAmount") or 0)
    for b in meta.get("postTokenBalances") or []:
        key = (b.get("accountIndex"), b.get("mint"), (b.get("owner") or ""))
        post = float(((b.get("uiTokenAmount") or {}).get("uiAmountString")) or (b.get("uiTokenAmount") or {}).get("uiAmount") or 0)
        if b.get("owner") == pay_to and post > pre.get(key, 0):
            return True
    return False


def structural_proof(rec, order_id, email, product=None, target=None):
    """Check the paid record's required verifier fields. Does not look at the chain."""
    if not rec or rec.get("status") != "paid" or rec.get("product") not in PRODUCTS:
        return "order not found as paid yet; try again after on-chain confirmation"
    if product and rec.get("product") != product:
        return "paid record product does not match the fulfilment request"
    if target and rec.get("target") and rec["target"] != target:
        return "target does not match the paid order"
    if not rec.get("tx"):
        return "paid record is missing the on-chain transaction signature"
    matched = rec.get("matched_by")
    if matched not in ("reference", "memo"):
        return "payment must be matched by reference or memo only (not by amount)"
    if matched == "memo" and rec.get("memo") not in (None, "", order_id) and rec.get("memo") != order_id:
        return "paid record memo does not match the order ID"
    if matched == "reference" and not rec.get("reference"):
        return "paid record is missing the Solana Pay reference"
    stored = _norm_email(rec.get("email"))
    if not stored or not EMAIL_RE.match(stored):
        return "paid record has no delivery email captured at order time"
    got = _norm_email(email)
    if not EMAIL_RE.match(got):
        return "a valid email is required"
    if got != stored:
        return "email does not match the email captured at order time"
    expected = config.approved_pay_to()
    if rec.get("pay_to") and rec["pay_to"] != expected:
        return "paid record pay_to is not the approved Sales address"
    return None


def confirm_on_chain(rec, order_id, rpc, pay_to):
    """Re-verify the stored tx: finalized success, recipient is pay_to, match by reference or memo only."""
    if rec.get("matched_by") not in ("reference", "memo"):
        return False, "payment must be matched by reference or memo only (not by amount)"
    if not rec.get("tx"):
        return False, "transaction not found or not finalized"
    tx = rpc.transaction(rec.get("tx"))
    if not tx:
        return False, "transaction not found or not finalized"
    if (tx.get("meta") or {}).get("err"):
        return False, "transaction failed"
    # Fail closed: only 'finalized' is accepted. Missing status, 'confirmed', or any
    # other value is rejected, even if getTransaction was requested at commitment finalized.
    status = tx.get("confirmationStatus")
    if status is None:
        status = (tx.get("meta") or {}).get("confirmationStatus")
    if status != "finalized":
        return False, "transaction is not finalized"
    if not _pay_to_received(tx, pay_to):
        return False, "transaction does not pay the approved Sales address"
    keys = _keys(tx)
    if rec.get("matched_by") == "reference":
        ref = rec.get("reference")
        if not ref or ref not in keys:
            return False, "Solana Pay reference is not in the transaction account keys"
    else:
        if order_id not in _memos(tx):
            return False, "transaction memo does not match the order ID"
    return True, None


def require_verified_payment(order_id, email, product=None, state_dir="state",
                             rpc=None, confirm=None, target=None):
    """Return (paid_record, None) or (None, error_string). Re-checks the chain unless `confirm` is passed."""
    if not ORDER_RE.match(order_id or ""):
        return None, "invalid order_id"
    rec = _load(Store(state_dir).paid_path).get(order_id)
    err = structural_proof(rec, order_id, email, product=product, target=target)
    if err:
        return None, err
    pay_to = config.approved_pay_to()
    if confirm is None:
        def confirm(rec, _oid=order_id, _rpc=rpc, _pay=pay_to):
            return confirm_on_chain(rec, _oid, _rpc or Rpc(), _pay)
    ok, err = confirm(rec)
    if not ok:
        return None, err or "verifier could not confirm the payment"
    return rec, None
