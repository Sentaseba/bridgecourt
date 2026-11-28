# LI.FI Status API — verified notes for BridgeCourt

Verified 2026-11-28 from official LI.FI documentation (docs.li.fi) only.

## 1. The status endpoint

- **Base URL:** `https://li.quest/v1`
- **Endpoint:** `GET /v1/status` — "Check the status of a cross-chain transfer"
- **Full form used by BridgeCourt:**
  `https://li.quest/v1/status?txHash=<SENDING_TX_HASH>` and, when the source
  chain is known, `&fromChain=<CHAIN_ID>` appended (recommended by LI.FI for
  speed; BridgeCourt exposes it as an optional argument).

Query parameters (official API reference):

| Param       | Required | Meaning                                             |
|-------------|----------|-----------------------------------------------------|
| `txHash`    | **Yes**  | Transaction hash of the sending (source-chain) tx   |
| `fromChain` | No       | Source chain ID (recommended — speeds up lookup)    |
| `toChain`   | No       | Destination chain ID                                |
| `bridge`    | No       | Bridge/tool identifier from the quote (e.g. `stargateV2`) |

The same endpoint also accepts a receiving tx hash or a LI.FI `transactionId`
as the `txHash` value (per the status-tracking guide).

Sources:
- https://docs.li.fi/api-reference/check-the-status-of-a-cross-chain-transfer
- https://docs.li.fi/introduction/user-flows-and-examples/status-tracking
- https://docs.li.fi/agents/workflows/status-recovery

## 2. API key requirement — NONE for the public endpoint

Official API overview (https://docs.li.fi/api-reference/introduction),
Authentication section, verbatim:

> "All LI.FI APIs do not require API key. API key is only needed for higher
> rate limits."

An optional key is sent as the `x-lifi-api-key` header and only raises rate
limits (limits are counted per IP without a key). BridgeCourt therefore calls
`/v1/status` **keyless** against `https://li.quest/v1` — no secret ever needs
to exist inside the contract. (Some third-party skill pages show the key
header in their examples; the official docs are explicit that it is optional.)

## 3. Status enum and substatuses

Primary `status` values (official):

| Status      | Meaning                                                              |
|-------------|----------------------------------------------------------------------|
| `NOT_FOUND` | Transaction doesn't exist or not yet mined / not yet indexed        |
| `INVALID`   | Hash is not tied to the requested tool (not a LI.FI transfer)        |
| `PENDING`   | Bridging is still in progress                                        |
| `DONE`      | Transaction finished — check `substatus` for the actual outcome      |
| `FAILED`    | Bridging process failed                                              |

`substatus` values when `status = DONE`:

| Substatus   | Meaning                                             |
|-------------|-----------------------------------------------------|
| `COMPLETED` | Success — received the exact requested token        |
| `PARTIAL`   | Partial success — received a different token, full value |
| `REFUNDED`  | Failed with refund — tokens returned to the sender  |

Important edge case (official): an unknown/not-yet-indexed hash may return
**HTTP 404 with error `code: 1003`**, and clients should also handle a 200
response whose `status` is `NOT_FOUND`. LI.FI stresses that neither proves
the transfer failed — it may simply not be indexed yet. BridgeCourt maps this
case to `PENDING`, never to `NOT_DELIVERED`.

## 4. Response shape (fields BridgeCourt reads)

From the official API-reference example response (`status: DONE`,
`substatus: COMPLETED`, tool `stargateV2Bus`):

- `transactionId` — LI.FI's internal transfer id (equals the sending hash for
  this example).
- `status`, `substatus`, `substatusMessage` — outcome (see §3).
- `tool` — bridge/exchange tool that executed the transfer.
- `sending.txHash`, `sending.amount`, `sending.token{symbol, decimals,
  chainId, address, ...}`, `sending.chainId`, `sending.timestamp`.
- `receiving.txHash`, `receiving.amount`, `receiving.token{...}`,
  `receiving.chainId`, `receiving.timestamp` — `receiving` (and its `txHash`)
  is absent while a transfer is still in flight.
- `fromAddress`, `toAddress`, `feeCosts[]`, `lifiExplorerLink`,
  `bridgeExplorerLink`, `metadata.integrator`.

BridgeCourt stores: verdict category, raw `status`, `substatus`,
`sending.txHash`, `receiving.txHash` (if present), `sending.amount`,
`receiving.amount` (if present), `tool`, `lifiExplorerLink` (if present).

## 5. Verdict mapping used by the contract

| LI.FI status / substatus   | BridgeCourt verdict        |
|----------------------------|----------------------------|
| `DONE` + `COMPLETED`       | `DELIVERED_AS_PROMISED`    |
| `DONE` + `PARTIAL`         | `DELIVERED_AS_PROMISED` (full value arrived, in a different token — raw substatus is stored so the nuance stays auditable) |
| `DONE` + `REFUNDED`        | `NOT_DELIVERED` (funds went back to the sender) |
| `DONE` + any other / no substatus | `DELIVERED_AS_PROMISED` (the transfer finished; REFUNDED is the only DONE outcome where value went back instead of arriving) |
| `FAILED`                   | `NOT_DELIVERED`            |
| `INVALID`                  | `NOT_DELIVERED` (no real LI.FI transfer stands behind the hash) |
| `PENDING`                  | `PENDING`                  |
| `NOT_FOUND` / HTTP 404 (code 1003) / unreachable or unparsable response | `PENDING` (not yet indexed is not a failure — per LI.FI's own warning) |

## 6. LI.FI is an Internet Court partner — CONFIRMED from official sources

- Official Internet Court blog, dispatch "LI.FI: Any Chain, Any Token"
  (https://www.internetcourt.org/blog/lifi-any-chain-any-token):
  "On July 14, 2026, **LI.FI** joined our launch panel, alongside **Kleros**
  and **OpenServ**…" and, in its "In the skill" section: "The Internet Court
  skill includes **LI.FI**'s two official skills: one covering its full API
  with recipes for agents, and one for one-to-one stablecoin swaps."
  In the Internet Court stack, LI.FI sits in the **execution** layer — "the
  part where value actually has to arrive" — which is exactly the layer
  BridgeCourt adjudicates.
- The official blog index (https://www.internetcourt.org/blog) lists the same
  dispatch among the consortium dispatches (entry 10, July 14, 2026).
- Corroboration: the Internet Court launch press release (July 2, 2026, same
  blog) announces the 27-company consortium; LI.FI's launch-panel role is
  documented in its own dispatch above.

Independent in-ecosystem corroboration: an accepted Mission 104 entry,
"Route Court" (Dave Dave, 320 pts, seen in the portal 2026-11-28), is itself
built on LI.FI — stewards have already accepted LI.FI as the partner in a
submission to this very mission.
