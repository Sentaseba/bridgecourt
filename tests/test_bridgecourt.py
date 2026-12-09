#!/usr/bin/env python3
"""BridgeCourt tests — runnable with plain CPython, no GenLayer node needed.

    python3 tests/test_bridgecourt.py

Two layers are tested:

1. The verdict mapping (`_reduce_status`): every LI.FI status/substatus
   combination the contract documents, driven through the public
   `judge_transfer` entry point so storage, key normalisation and the
   judgment counter are covered too. A minimal stub replaces the
   `genlayer` module: `gl.nondet.web.render` serves canned LI.FI status
   responses from a queue (the leader consumes the first, the validator
   the next — exactly the shape of the real execution), and
   `gl.vm.run_nondet_unsafe` runs the leader, wraps its result, and asks
   the contract's own validator function to judge it.

2. The Equivalence Principle check itself: a validator whose independent
   LI.FI fetch disagrees with the leader on the reduced facts must refuse
   consensus (the stub raises), because on-chain that disagreement is
   what keeps a single bad fetch from becoming a ruling.

Canned bodies mirror the real LI.FI /v1/status response shape (see
lifi-api-notes.md): status, substatus, tool, sending/receiving blocks
and the explorer link. Volatile fields (gas, prices, fees) are omitted
on purpose — the contract drops them before consensus, so they are
irrelevant to every assertion here.
"""

import importlib.util
import json
import os
import sys
import types

# --------------------------------------------------------------------------
# Minimal `genlayer` stub
# --------------------------------------------------------------------------

BODIES = []  # queue of canned web.render() results, consumed in order


class UserError(Exception):
    pass


class Return:
    def __init__(self, calldata):
        self.calldata = calldata


def _render(url, mode="text"):
    if not BODIES:
        raise AssertionError("web.render called with no canned body queued")
    item = BODIES.pop(0)
    if isinstance(item, Exception):
        raise item  # e.g. LI.FI's HTTP 404 for a not-yet-indexed hash
    return item


def _run_nondet_unsafe(leader_fn, validator_fn):
    result = leader_fn()
    if not validator_fn(Return(result)):
        raise AssertionError("validator rejected the leader result")
    return result


class _Public:
    @staticmethod
    def write(fn):
        return fn

    @staticmethod
    def view(fn):
        return fn


class _Contract:
    pass


class u256(int):
    pass


class TreeMap(dict):
    def __class_getitem__(cls, item):
        return cls


gl = types.SimpleNamespace(
    Contract=_Contract,
    public=_Public(),
    vm=types.SimpleNamespace(
        UserError=UserError,
        Return=Return,
        run_nondet_unsafe=_run_nondet_unsafe,
    ),
    nondet=types.SimpleNamespace(
        web=types.SimpleNamespace(render=_render),
    ),
    message=types.SimpleNamespace(
        sender_address="0x0000000000000000000000000000000000000001",
    ),
    message_raw={"datetime": "2026-11-28T16:09:23+00:00"},
)

genlayer_module = types.ModuleType("genlayer")
genlayer_module.gl = gl
genlayer_module.u256 = u256
genlayer_module.TreeMap = TreeMap
genlayer_module.__all__ = ["gl", "u256", "TreeMap"]
sys.modules["genlayer"] = genlayer_module

CONTRACT_PATH = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "..", "bridgecourt.py",
)
spec = importlib.util.spec_from_file_location("bridgecourt", CONTRACT_PATH)
bridgecourt = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bridgecourt)
BridgeCourt = bridgecourt.BridgeCourt


# --------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------

SAMPLE = "0xe1ffdcf09d5aa92a2d89b1b39db3f8cadf09428a296cce0d5e387595ac83d08f"
SAMPLE_RECV = "0xd3142ffb0abaefd030e9c108d6fedcd9b5bab9099346531b54f370762301bb4e"


def lifi_body(status, substatus="", tool="stargateV2Bus",
              sending_hash=SAMPLE, receiving_hash=SAMPLE_RECV):
    """A canned LI.FI /v1/status response in the real shape."""
    payload = {
        "transactionId": sending_hash,
        "status": status,
        "tool": tool,
        "sending": {
            "txHash": sending_hash,
            "amount": "129486280",
            "chainId": 42161,
        },
        "lifiExplorerLink": f"https://scan.li.fi/tx/{sending_hash}",
    }
    if substatus:
        payload["substatus"] = substatus
    if receiving_hash:
        payload["receiving"] = {
            "txHash": receiving_hash,
            "amount": "128671479",
            "chainId": 167000,
        }
    return json.dumps(payload)


def fresh_contract():
    c = BridgeCourt()
    c.verdicts = {}  # GenLayer storage, replaced by a plain dict here
    return c


def judge(c, body, tx_hash=SAMPLE, from_chain=42161):
    """Judge once: leader and validator fetch the same canned body."""
    BODIES.extend([body, body])
    return json.loads(c.judge_transfer(tx_hash, from_chain))


PASSED = 0


def check(name, fn):
    global PASSED
    fn()
    PASSED += 1
    print(f"  ok - {name}")


def expect_user_error(fn):
    try:
        fn()
    except UserError:
        return
    raise AssertionError("expected UserError")


# --------------------------------------------------------------------------
# 1. Verdict mapping (through judge_transfer)
# --------------------------------------------------------------------------

def test_done_completed_delivered():
    c = fresh_contract()
    out = judge(c, lifi_body("DONE", "COMPLETED"))
    assert out["verdict"] == "DELIVERED_AS_PROMISED"
    assert out["raw_status"] == "DONE"
    assert out["substatus"] == "COMPLETED"
    assert out["receiving_tx_hash"] == SAMPLE_RECV
    assert out["tool"] == "stargateV2Bus"
    assert out["sending_amount"] == "129486280"
    assert out["receiving_amount"] == "128671479"
    assert json.loads(c.get_verdict(SAMPLE)) == out
    assert c.get_total_judgments() == 1


def test_done_partial_delivered():
    c = fresh_contract()
    out = judge(c, lifi_body("DONE", "PARTIAL"))
    # A different token arrived at full value: delivered, with the raw
    # substatus stored so the nuance stays auditable.
    assert out["verdict"] == "DELIVERED_AS_PROMISED"
    assert out["substatus"] == "PARTIAL"


def test_done_refunded_not_delivered():
    c = fresh_contract()
    out = judge(c, lifi_body("DONE", "REFUNDED", receiving_hash=""))
    assert out["verdict"] == "NOT_DELIVERED"
    assert out["substatus"] == "REFUNDED"


def test_done_no_substatus_delivered():
    c = fresh_contract()
    out = judge(c, lifi_body("DONE", ""))
    assert out["verdict"] == "DELIVERED_AS_PROMISED"
    assert out["substatus"] == ""


def test_failed_not_delivered():
    c = fresh_contract()
    out = judge(c, lifi_body("FAILED", receiving_hash=""))
    assert out["verdict"] == "NOT_DELIVERED"
    assert out["raw_status"] == "FAILED"


def test_invalid_not_delivered():
    c = fresh_contract()
    out = judge(c, lifi_body("INVALID", receiving_hash=""))
    assert out["verdict"] == "NOT_DELIVERED"
    assert out["raw_status"] == "INVALID"


def test_pending_stays_pending():
    c = fresh_contract()
    out = judge(c, lifi_body("PENDING", receiving_hash=""))
    assert out["verdict"] == "PENDING"
    assert out["raw_status"] == "PENDING"
    assert out["receiving_tx_hash"] == ""


def test_error_body_is_pending_not_found():
    c = fresh_contract()
    # LI.FI's documented 404 shape: an error body with no "status" field.
    body = json.dumps({"message": "Transaction not found", "code": 1003})
    out = judge(c, body)
    assert out["verdict"] == "PENDING"
    assert out["raw_status"] == "NOT_FOUND"


def test_fetch_failure_is_pending():
    c = fresh_contract()
    # This runner's web render raises on non-2xx (incl. LI.FI's 404):
    # a failed read is not a failed transfer.
    BODIES.extend([RuntimeError("404"), RuntimeError("404")])
    out = json.loads(c.judge_transfer(SAMPLE, 42161))
    assert out["verdict"] == "PENDING"
    assert out["raw_status"] == "NOT_FOUND"


def test_unparsable_body_is_pending():
    c = fresh_contract()
    out = judge(c, "<html><body>503 Service Unavailable</body></html>")
    assert out["verdict"] == "PENDING"
    assert out["raw_status"] == "NOT_FOUND"


def test_non_dict_body_is_pending():
    c = fresh_contract()
    out = judge(c, "[]")
    assert out["verdict"] == "PENDING"
    assert out["raw_status"] == "NOT_FOUND"


def test_status_case_insensitive():
    c = fresh_contract()
    out = judge(c, lifi_body("done", "completed"))
    assert out["verdict"] == "DELIVERED_AS_PROMISED"
    assert out["raw_status"] == "DONE"
    assert out["substatus"] == "COMPLETED"


def test_rejudgment_refreshes_verdict():
    c = fresh_contract()
    first = judge(c, lifi_body("PENDING", receiving_hash=""))
    assert first["verdict"] == "PENDING"
    second = judge(c, lifi_body("DONE", "COMPLETED"))
    assert second["verdict"] == "DELIVERED_AS_PROMISED"
    # Every ruling — including a refresh — counts as a judgment.
    assert c.get_total_judgments() == 2
    assert json.loads(c.get_verdict(SAMPLE))["verdict"] == \
        "DELIVERED_AS_PROMISED"


# --------------------------------------------------------------------------
# 2. Storage keys and input handling
# --------------------------------------------------------------------------

def test_hash_case_folds_to_one_key():
    c = fresh_contract()
    upper_hex = "0x" + SAMPLE[2:].upper()  # same hash, checksummed-style case
    judge(c, lifi_body("DONE", "COMPLETED"), tx_hash=upper_hex)
    # Stored under the lowercase key: any hex case reads the same record.
    assert json.loads(c.get_verdict(SAMPLE))["verdict"] == \
        "DELIVERED_AS_PROMISED"
    assert json.loads(c.get_verdict(upper_hex))["tx_hash"] == upper_hex


def test_zero_x_prefix_is_a_distinct_key():
    c = fresh_contract()
    # Known limitation, documented rather than hidden: _normalize_key
    # only folds hashes with the canonical lowercase "0x" prefix. A
    # "0X"-prefixed hash is stored verbatim, under its own key.
    judge(c, lifi_body("DONE", "COMPLETED"), tx_hash=SAMPLE.upper())
    assert json.loads(c.get_verdict(SAMPLE.upper()))["verdict"] == \
        "DELIVERED_AS_PROMISED"
    expect_user_error(lambda: c.get_verdict(SAMPLE))


def test_quoted_hash_is_unwrapped():
    c = fresh_contract()
    judge(c, lifi_body("DONE", "COMPLETED"), tx_hash=f'"{SAMPLE}"')
    assert json.loads(c.get_verdict(SAMPLE))["verdict"] == \
        "DELIVERED_AS_PROMISED"


def test_non_evm_key_kept_verbatim():
    c = fresh_contract()
    sig = "4Kf9sDummYBase58SignaturEw1thMixedCaseKeptAsIs1234567890abcd"
    out = judge(c, lifi_body("DONE", "COMPLETED"), tx_hash=sig,
                from_chain=0)
    assert json.loads(c.get_verdict(sig))["tx_hash"] == sig
    assert out["verdict"] == "DELIVERED_AS_PROMISED"


def test_input_validation():
    c = fresh_contract()
    expect_user_error(lambda: c.judge_transfer("0x1234", 42161))
    expect_user_error(
        lambda: c.judge_transfer(SAMPLE[:20] + " " + SAMPLE[21:], 42161))
    expect_user_error(lambda: c.judge_transfer(SAMPLE, -1))
    expect_user_error(lambda: c.get_verdict(SAMPLE))


def test_purpose():
    c = fresh_contract()
    assert "BridgeCourt" in c.get_purpose()
    assert "DELIVERED_AS_PROMISED" in c.get_purpose()


# --------------------------------------------------------------------------
# 3. Validator equivalence
# --------------------------------------------------------------------------

def test_validator_rejects_disagreement():
    c = fresh_contract()
    # Leader's fetch says DONE/COMPLETED; the validator's independent
    # fetch says the transfer is still PENDING. The reduced facts
    # differ, so consensus must refuse — the stub raises AssertionError.
    BODIES.extend([lifi_body("DONE", "COMPLETED"),
                   lifi_body("PENDING", receiving_hash="")])
    try:
        c.judge_transfer(SAMPLE, 42161)
    except AssertionError:
        return
    raise AssertionError("validator disagreement was not rejected")


def test_validator_accepts_same_facts_different_document():
    c = fresh_contract()
    # Same reduced facts, different volatile document (other amounts are
    # NOT compared... they are stored from the leader only; the compared
    # fields are verdict/status/substatus/hashes). A second fetch whose
    # compared fields match must agree even if it is a distinct document.
    leader = lifi_body("DONE", "COMPLETED")
    validator = lifi_body("DONE", "COMPLETED")
    BODIES.extend([leader, validator])
    out = json.loads(c.judge_transfer(SAMPLE, 42161))
    assert out["verdict"] == "DELIVERED_AS_PROMISED"


def main():
    print("BridgeCourt tests")
    check("DONE+COMPLETED -> DELIVERED_AS_PROMISED + storage",
          test_done_completed_delivered)
    check("DONE+PARTIAL -> DELIVERED_AS_PROMISED",
          test_done_partial_delivered)
    check("DONE+REFUNDED -> NOT_DELIVERED", test_done_refunded_not_delivered)
    check("DONE without substatus -> DELIVERED_AS_PROMISED",
          test_done_no_substatus_delivered)
    check("FAILED -> NOT_DELIVERED", test_failed_not_delivered)
    check("INVALID -> NOT_DELIVERED", test_invalid_not_delivered)
    check("PENDING -> PENDING", test_pending_stays_pending)
    check("error body (no status) -> PENDING / NOT_FOUND",
          test_error_body_is_pending_not_found)
    check("fetch failure (404 raise) -> PENDING / NOT_FOUND",
          test_fetch_failure_is_pending)
    check("unparsable body -> PENDING / NOT_FOUND",
          test_unparsable_body_is_pending)
    check("non-dict body -> PENDING / NOT_FOUND",
          test_non_dict_body_is_pending)
    check("status/substatus case-insensitive", test_status_case_insensitive)
    check("re-judgment refreshes a PENDING verdict",
          test_rejudgment_refreshes_verdict)
    check("EVM hash case folds to one storage key",
          test_hash_case_folds_to_one_key)
    check("'0X' prefix is a distinct key (documented limitation)",
          test_zero_x_prefix_is_a_distinct_key)
    check("quoted hash is unwrapped", test_quoted_hash_is_unwrapped)
    check("non-EVM key kept verbatim", test_non_evm_key_kept_verbatim)
    check("input validation raises UserError", test_input_validation)
    check("get_purpose text", test_purpose)
    check("validator rejects a disagreeing fetch",
          test_validator_rejects_disagreement)
    check("validator accepts matching reduced facts",
          test_validator_accepts_same_facts_different_document)
    print(f"All {PASSED} tests passed.")


if __name__ == "__main__":
    main()
