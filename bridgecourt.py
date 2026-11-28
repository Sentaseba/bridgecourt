# { "Depends": "py-genlayer:1jb45aa8ynh2a9c9xn3b7qqh8sm5q93hwfp7jqmwsfhh8jpz09h6" }

# Always put the above line first in the contract file
# In actual genlayer network `:latest` is not allowed and hash must be specified

# `from genlayer import *` brings `gl` itself, the type aliases (u256, ...)
# and the storage types (TreeMap, ...) into scope — the official import style
from genlayer import *

import json
from datetime import datetime, timezone

# ---------------------------------------------------------------------------
# BridgeCourt — an Internet Court for cross-chain transfers.
#
# Anyone can ask the court to judge a LI.FI transfer: the contract reads the
# transfer's live status from LI.FI's public API (no API key required — see
# LI.FI's API overview: "All LI.FI APIs do not require API key"), reduces it
# to one verdict category, and GenLayer's validators must agree on that
# category before it is written to storage. The stored verdict is a public,
# queryable judgment — e.g. an escrow can be released only once BridgeCourt
# has ruled DELIVERED_AS_PROMISED.
#
# LI.FI is the partner: it is the execution layer of the Internet Court stack
# (official dispatch: internetcourt.org/blog/lifi-any-chain-any-token), and
# this contract adjudicates exactly the moment LI.FI exists for — the moment
# value has to arrive on another chain.
# ---------------------------------------------------------------------------

LIFI_STATUS_ENDPOINT = "https://li.quest/v1/status"

VERDICTS = ("DELIVERED_AS_PROMISED", "NOT_DELIVERED", "PENDING")

PURPOSE = (
    "BridgeCourt is an Internet Court for cross-chain transfers. It reads a "
    "LI.FI transfer's live status from LI.FI's public API and records a "
    "validator-consensus verdict - DELIVERED_AS_PROMISED, NOT_DELIVERED or "
    "PENDING - that anyone can query, for example to release escrow only "
    "when a bridge delivery has been judged to have arrived as promised."
)


class BridgeCourt(gl.Contract):
    total_judgments: u256
    verdicts: TreeMap[str, str]

    def __init__(self):
        self.total_judgments = u256(0)

    # -- helpers -----------------------------------------------------------

    def _normalize_key(self, tx_hash: str) -> str:
        # EVM hashes are case-insensitive hex: fold them to lowercase so the
        # same transfer always lands on the same storage key. Anything else
        # (e.g. a base58 Solana signature, which IS case-sensitive) is kept
        # exactly as submitted.
        h = tx_hash.strip()
        if len(h) == 66 and h.startswith("0x"):
            try:
                int(h[2:], 16)
                return h.lower()
            except Exception:
                return h
        return h

    def _tx_timestamp(self) -> int:
        # GenVM pins the clock to the transaction datetime, identical on
        # every validator (docs.genlayer.com — Transaction Context). It is
        # exposed as an ISO-8601 string on gl.message_raw["datetime"].
        try:
            raw = gl.message_raw.get("datetime")
            if raw:
                dt = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone.utc)
                return int(dt.timestamp())
        except Exception:
            pass
        return 0

    def _reduce_status(self, payload) -> dict:
        # Reduce one raw LI.FI /status response to the few stable facts the
        # court records. Everything volatile in the raw document (gas data,
        # prices, fee costs, step lists) is dropped here, on purpose: the
        # leader and the validators fetch the API independently, and only
        # these reduced fields are ever compared for consensus.
        reduced = {
            "verdict": "PENDING",
            "raw_status": "NOT_FOUND",
            "substatus": "",
            "sending_tx_hash": "",
            "receiving_tx_hash": "",
            "sending_amount": "",
            "receiving_amount": "",
            "tool": "",
            "lifi_explorer_link": "",
        }
        if not isinstance(payload, dict):
            return reduced

        status = str(payload.get("status", "")).strip().upper()
        if len(status) == 0:
            # LI.FI answers an unknown / not-yet-indexed hash with an error
            # body (HTTP 404, code 1003) that has no "status" field. That is
            # NOT_FOUND — and per LI.FI's docs it never proves a failure.
            return reduced
        reduced["raw_status"] = status

        substatus = str(payload.get("substatus", "")).strip().upper()
        reduced["substatus"] = substatus
        reduced["tool"] = str(payload.get("tool", "")).strip()
        reduced["lifi_explorer_link"] = str(
            payload.get("lifiExplorerLink", "")
        ).strip()

        sending = payload.get("sending")
        if isinstance(sending, dict):
            reduced["sending_tx_hash"] = str(sending.get("txHash", "")).strip()
            reduced["sending_amount"] = str(sending.get("amount", "")).strip()
        receiving = payload.get("receiving")
        if isinstance(receiving, dict):
            reduced["receiving_tx_hash"] = str(receiving.get("txHash", "")).strip()
            reduced["receiving_amount"] = str(receiving.get("amount", "")).strip()

        # The judgment itself. Mapping (also documented in the README):
        #   DONE + COMPLETED / PARTIAL -> DELIVERED_AS_PROMISED
        #       (PARTIAL = a different token arrived, at full value; the raw
        #        substatus is stored, so the nuance stays auditable)
        #   DONE + REFUNDED            -> NOT_DELIVERED (funds went back)
        #   FAILED / INVALID           -> NOT_DELIVERED
        #   PENDING / NOT_FOUND / else -> PENDING (never punish a transfer
        #       for merely not being indexed yet)
        if status == "DONE":
            if substatus == "REFUNDED":
                reduced["verdict"] = "NOT_DELIVERED"
            else:
                reduced["verdict"] = "DELIVERED_AS_PROMISED"
        elif status == "FAILED" or status == "INVALID":
            reduced["verdict"] = "NOT_DELIVERED"
        else:
            reduced["verdict"] = "PENDING"
        return reduced

    def _fetch_and_reduce(self, tx_hash: str, from_chain: int) -> dict:
        # The single nondeterministic step: read LI.FI's live status API.
        # Keyless public endpoint — https://li.quest/v1/status
        url = f"{LIFI_STATUS_ENDPOINT}?txHash={tx_hash}"
        if from_chain > 0:
            url += f"&fromChain={from_chain}"
        try:
            body = gl.nondet.web.render(url, mode="text")
        except Exception:
            # This runner's web render RAISES on any non-2xx answer —
            # including LI.FI's documented 404 for a not-yet-indexed hash.
            # A failed read is not a failed transfer: record no facts,
            # verdict PENDING, and let a later re-judgment settle it.
            return self._reduce_status(None)
        if body is None:
            return self._reduce_status(None)
        try:
            payload = json.loads(str(body))
        except Exception:
            return self._reduce_status(None)
        return self._reduce_status(payload)

    # -- write -------------------------------------------------------------

    @gl.public.write
    def judge_transfer(self, tx_hash: str, from_chain: u256) -> str:
        # Judge (or re-judge) one LI.FI transfer. Pass the sending chain's
        # transaction hash and, if known, its chain id (0 = unknown; LI.FI
        # recommends fromChain for a faster lookup). Re-judging the same
        # hash simply refreshes the stored verdict — that is how a PENDING
        # ruling becomes final once the bridge settles.
        # Normalize defensively: some clients/CLI parsers wrap a hash in
        # literal quote characters; a quoted hash is the same transfer.
        tx_hash = tx_hash.strip().strip('"').strip("'").strip()
        if len(tx_hash) < 32 or len(tx_hash) > 128:
            raise gl.vm.UserError("tx_hash must be a single transaction hash")
        for ch in tx_hash:
            if ch.isspace():
                raise gl.vm.UserError("tx_hash must not contain spaces")
        chain_id = int(from_chain)
        if chain_id < 0:
            raise gl.vm.UserError("from_chain must be 0 or a chain id")
        key = self._normalize_key(tx_hash)

        def leader_fn() -> dict:
            return self._fetch_and_reduce(tx_hash, chain_id)

        def validator_fn(leader_result) -> bool:
            if not isinstance(leader_result, gl.vm.Return):
                return False
            data = leader_result.calldata
            if not isinstance(data, dict):
                return False
            if data.get("verdict") not in VERDICTS:
                return False
            try:
                mine = self._fetch_and_reduce(tx_hash, chain_id)
            except Exception:
                return False
            # Equivalence principle: validators agree on the reduced
            # judgment — verdict, raw status, substatus and the two
            # transfer hashes — never on the raw API document, whose
            # volatile fields (gas, prices, fees) may differ between
            # independent fetches without changing the facts of the case.
            for field in (
                "verdict",
                "raw_status",
                "substatus",
                "sending_tx_hash",
                "receiving_tx_hash",
            ):
                if mine.get(field) != data.get(field):
                    return False
            return True

        outcome = gl.vm.run_nondet_unsafe(leader_fn, validator_fn)

        record = {
            "tx_hash": tx_hash,
            "verdict": outcome["verdict"],
            "raw_status": outcome["raw_status"],
            "substatus": outcome["substatus"],
            "sending_tx_hash": outcome["sending_tx_hash"],
            "receiving_tx_hash": outcome["receiving_tx_hash"],
            "sending_amount": outcome["sending_amount"],
            "receiving_amount": outcome["receiving_amount"],
            "tool": outcome["tool"],
            "lifi_explorer_link": outcome["lifi_explorer_link"],
            "judged_by": str(gl.message.sender_address),
            "judged_at": self._tx_timestamp(),
        }
        record_json = json.dumps(record)
        self.verdicts[key] = record_json
        self.total_judgments = self.total_judgments + u256(1)
        return record_json

    # -- views -------------------------------------------------------------

    @gl.public.view
    def get_verdict(self, tx_hash: str) -> str:
        key = self._normalize_key(tx_hash)
        try:
            return self.verdicts[key]
        except Exception:
            raise gl.vm.UserError("No verdict recorded for this transfer yet")

    @gl.public.view
    def get_total_judgments(self) -> u256:
        return self.total_judgments

    @gl.public.view
    def get_purpose(self) -> str:
        return PURPOSE
