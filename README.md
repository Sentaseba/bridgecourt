# BridgeCourt

**An Internet Court for cross-chain transfers.**

BridgeCourt is a GenLayer Intelligent Contract that judges LI.FI transfers.
Give it the transaction hash of a cross-chain transfer executed through
LI.FI, and the contract reads the transfer's live status from LI.FI's public
API, reduces it to a single verdict — and GenLayer's validators must reach
consensus on that verdict before it is written on-chain:

- `DELIVERED_AS_PROMISED` — the value arrived on the destination chain
- `NOT_DELIVERED` — the transfer failed, was refunded, or never existed
- `PENDING` — the transfer is still in flight (or not yet indexed)

The verdict is stored publicly, keyed by the transfer's transaction hash,
together with the evidence behind it: LI.FI's raw status and substatus, the
sending and receiving transaction hashes, the amounts, the bridge tool used,
and a link to the transfer on LI.FI's explorer. Anyone can query it — for
example, an escrow arrangement can release funds only once BridgeCourt has
ruled `DELIVERED_AS_PROMISED`.

Built for **GenLayer Mission 104 — "Internet Court: Partner Demo Lab"**
(Builders Working Group), with **LI.FI** as the partner integration.

- **Deployed contract (GenLayer Studionet):** `0x0af5480b851A708bCCb078A7f9A8A40b077A57c1`
- **Explorer:** https://explorer-studio.genlayer.com/address/0x0af5480b851A708bCCb078A7f9A8A40b077A57c1
<!-- PLACEHOLDER: demo video link -->
- **Demo video (44s):** [bridgecourt-demo.mp4](https://github.com/Sentaseba/bridgecourt/blob/main/bridgecourt-demo.mp4)

## Why GenLayer is used meaningfully

A normal smart contract cannot answer the question BridgeCourt answers.
"Did this bridge transfer actually deliver what was promised?" depends on
live, off-chain, ever-changing evidence: a status document served by LI.FI's
API, spread across two chains, that changes while the transfer is in flight.
There is no deterministic oracle value to read — someone has to *look at the
evidence and judge it*.

That is exactly GenLayer's model, and exactly the Internet Court idea:

1. **Live web evidence.** The contract fetches the transfer's current status
   from LI.FI's public status API through GenLayer's nondeterministic web
   access (`gl.nondet.web.render`). No oracle feed, no manual reporting.
2. **A judgment, not a lookup.** The raw API document is reduced by explicit,
   auditable rules (see the verdict mapping below) to one verdict category —
   including genuinely judgment-laden cases: a transfer LI.FI marks
   `DONE / PARTIAL` delivered full value in a *different* token; a
   `DONE / REFUNDED` transfer "finished" but delivered nothing. Code alone
   has no opinion about these; the court's rules state one, in the open.
3. **Consensus on the judgment.** Through the equivalence principle
   (`gl.vm.run_nondet_unsafe`), every validator independently fetches the
   LI.FI status and re-derives the verdict. Validators agree on the reduced
   facts — verdict, raw status, substatus, and the sending/receiving
   transaction hashes — never on the raw API document, whose volatile fields
   (gas, prices, fees) may differ between fetches without changing the facts
   of the case. A verdict enters storage only when the validators concur.
4. **A ruling anyone can act on.** The verdict is a permanent, public record.
   This is the adjudication layer Internet Court adds to agentic commerce,
   applied to the execution layer where LI.FI operates: the moment value has
   to arrive somewhere else.

## The partner: LI.FI

LI.FI is the liquidity aggregation and routing protocol behind a single API
for cross-chain quotes, routes and status across 60+ networks. It is a member
of the Internet Court consortium — it joined the Internet Court launch panel
on July 14, 2026, and the official Internet Court skill includes LI.FI's two
official skills (see the official dispatch:
<https://www.internetcourt.org/blog/lifi-any-chain-any-token>). In the
Internet Court stack LI.FI is the **execution** layer: "the part where value
actually has to arrive." BridgeCourt is the court that verifies it did.

### LI.FI integration details

- Endpoint: `GET https://li.quest/v1/status?txHash=<hash>[&fromChain=<id>]`
- **No API key is required** — per LI.FI's official API overview, "All LI.FI
  APIs do not require API key. API key is only needed for higher rate
  limits." BridgeCourt calls the endpoint keyless; no secret exists in the
  contract.
- LI.FI status values: `NOT_FOUND`, `INVALID`, `PENDING`, `DONE`, `FAILED`,
  with substatuses `COMPLETED`, `PARTIAL`, `REFUNDED` when `DONE`.
- Full verification notes: [`lifi-api-notes.md`](lifi-api-notes.md)
  (kept in the repo root next to the contract).

### Verdict mapping

| LI.FI status / substatus        | BridgeCourt verdict       |
|---------------------------------|---------------------------|
| `DONE` + `COMPLETED`            | `DELIVERED_AS_PROMISED`   |
| `DONE` + `PARTIAL`              | `DELIVERED_AS_PROMISED` (full value arrived in a different token; the raw substatus is stored so the nuance stays auditable) |
| `DONE` + `REFUNDED`             | `NOT_DELIVERED` (funds went back to the sender) |
| `DONE` + any other / no substatus | `DELIVERED_AS_PROMISED` (REFUNDED is the only DONE outcome where value went back) |
| `FAILED`                        | `NOT_DELIVERED`           |
| `INVALID`                       | `NOT_DELIVERED` (no real LI.FI transfer stands behind the hash) |
| `PENDING`                       | `PENDING`                 |
| `NOT_FOUND` / HTTP 404 (code 1003) / unreachable response | `PENDING` — LI.FI explicitly warns this never proves a failure; the transfer may simply not be indexed yet |

A verdict is not final just because it is stored: calling `judge_transfer`
again for the same hash re-reads LI.FI and refreshes the ruling — that is
how a `PENDING` judgment becomes final once the bridge settles.

## Contract API

File: [`bridgecourt.py`](bridgecourt.py) — no payable methods, no token
handling, and exactly one external read (the LI.FI status endpoint).

| Method | Type | Description |
|--------|------|-------------|
| `judge_transfer(tx_hash: str, from_chain: u256) -> str` | write | Fetch the LI.FI status for `tx_hash` (sending chain's hash; `from_chain` = source chain id, or `0` if unknown), reach validator consensus on the verdict, store it, and return the stored record as JSON. |
| `get_verdict(tx_hash: str) -> str` | view | Return the stored verdict record (JSON) for a transfer. Raises if the transfer has not been judged yet. EVM hashes are matched case-insensitively. |
| `get_total_judgments() -> u256` | view | How many judgments the court has issued (re-judgments count). |
| `get_purpose() -> str` | view | What this contract is, in its own words. |

A stored record looks like:

```json
{
  "tx_hash": "0xe1ff…d08f",
  "verdict": "DELIVERED_AS_PROMISED",
  "raw_status": "DONE",
  "substatus": "COMPLETED",
  "sending_tx_hash": "0xe1ff…d08f",
  "receiving_tx_hash": "0xd314…b4e",
  "sending_amount": "129486280",
  "receiving_amount": "128671479",
  "tool": "stargateV2Bus",
  "lifi_explorer_link": "https://scan.li.fi/tx/0xe1ff…d08f",
  "judged_by": "0x…",
  "judged_at": 1729164300
}
```

## Reproduce it yourself (GenLayer Studio)

Everything runs on **Studionet** (GenLayer's sandbox network, chain id
61999) with the Studio's built-in account — no wallet, no real funds.

1. Open <https://studio.genlayer.com/> and create a new file named
   `bridgecourt.py`.
2. Paste the **entire** contents of `bridgecourt.py` from this repository —
   including the first line
   (`# { "Depends": "py-genlayer:1jb45…" }`). That header pins the exact
   GenLayer Python runner the contract is written against; without it the
   schema will not load.
3. In **Run and Debug**, wait for the contract schema to load, then click
   **Deploy**. No constructor arguments are needed. If asked, fund the
   Studio account with the built-in **Fund account 💧** button (test GEN).
4. Call the write method **`judge_transfer`** with a real LI.FI transfer.
   A known-good sample — the worked example from LI.FI's own API
   documentation (Arbitrum → Taiko, USDT, via Stargate):
   - `tx_hash`: `0xe1ffdcf09d5aa92a2d89b1b39db3f8cadf09428a296cce0d5e387595ac83d08f`
   - `from_chain`: `42161`
5. Read the ruling back with **`get_verdict`** using the same hash.
   Expected verdict for the sample: `DELIVERED_AS_PROMISED`
   (LI.FI status `DONE`, substatus `COMPLETED`, receiving hash
   `0xd3142ffb0abaefd030e9c108d6fedcd9b5bab9099346531b54f370762301bb4e`).
6. Try a `PENDING` case: judge any very recent LI.FI transfer while it is
   still bridging, then call `judge_transfer` again after it settles and
   watch the stored verdict update.

## Notes and limitations

- Verdicts are judgments about LI.FI's status record at the moment of the
  call, reached by validator consensus. They are evidence for a decision
  (e.g. an escrow release rule), not a guarantee by LI.FI or GenLayer.
- `judged_at` is the GenLayer transaction timestamp (deterministic across
  validators), stored as a Unix timestamp.
- Amounts are stored as LI.FI reports them: integer strings in the token's
  smallest unit.
- Studionet is a sandbox. The same contract source targets any GenLayer
  network whose runner matches the pinned `Depends` header.

## Author

Built by **RORO** (GitHub [@Sentaseba](https://github.com/Sentaseba)) for
GenLayer Mission 104 — Internet Court: Partner Demo Lab.

<!-- PLACEHOLDER: license — add a LICENSE file (the author's other GenLayer
     project, genlayer-sourcecheck, uses MIT) -->
