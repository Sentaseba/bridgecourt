# BridgeCourt — Web App

A small, single-page web frontend for **BridgeCourt**, the GenLayer Intelligent
Contract that judges LI.FI cross-chain transfers and records a
validator-consensus verdict on-chain.

- **Contract (GenLayer Studionet, chain 61999):**
  `0x0af5480b851A708bCCb078A7f9A8A40b077A57c1`
- **Explorer:** https://explorer-studio.genlayer.com/address/0x0af5480b851A708bCCb078A7f9A8A40b077A57c1
- **Contract source & full docs:** https://github.com/Sentaseba/bridgecourt

## What it does

1. **Look up** the verdict already recorded for a LI.FI transfer
   (`get_verdict`, a free read — no wallet needed). The page also shows the
   live count of judgments the court has issued (`get_total_judgments`).
2. **Judge** a transfer: connect an EVM wallet on GenLayer Studionet, enter the
   transfer's sending transaction hash (and optionally its source chain ID),
   and submit `judge_transfer`. The page then handles the full transaction
   lifecycle honestly:
   - wallet connection and network switch to Studionet,
   - transaction submitted — hash shown, linked to the explorer,
   - live consensus status polled from the network (PENDING → PROPOSING →
     COMMITTING → REVEALING → ACCEPTED / FINALIZED),
   - the verdict rendered from the **stored on-chain record** read back with
     `get_verdict` — verdict, LI.FI raw status/substatus, sending/receiving
     hashes and amounts, bridge tool, LI.FI explorer link, judge and time.
   Nothing is mocked: every number and verdict on the page comes from the
   deployed contract or not at all.

## How it talks to the contract

Plain static HTML/CSS/JS — no build step. The page loads the official
**genlayer-js SDK v2.2.0** as an ES module from the jsDelivr CDN
(`https://cdn.jsdelivr.net/npm/genlayer-js@2.2.0/+esm`) and uses the
documented two-client pattern: a read-only client for views, and a
wallet-backed client (`window.ethereum`) for the `judge_transfer` write.
Reads were verified live against the deployed contract; the write path
follows the SDK's documented MetaMask flow and needs one live smoke test
(see the build report in the goal workspace).

## Run it locally

Any static file server works, e.g. from this folder:

```bash
python3 -m http.server 8080
# then open http://localhost:8080
```

(or `npx serve .`, or open via any static host preview). An internet
connection is required: the SDK loads from the CDN and the page talks to the
Studionet RPC (`https://studio.genlayer.com/api`). Judging requires a
browser wallet with a little test GEN on Studionet; lookups require nothing.

## Remaining steps to host it live

1. Copy this folder (`index.html`, `logo.svg`, `logo.png`, `README.md`) to a
   static host — GitHub Pages on the `Sentaseba/bridgecourt` repo is the
   natural fit (Settings → Pages → deploy from a folder/branch), or any
   equivalent static host.
2. Do the live smoke test on the hosted URL (see build report): SDK loads,
   total-judgments counter fills, sample lookup returns
   `DELIVERED_AS_PROMISED`, and one real `judge_transfer` from a wallet
   completes the full lifecycle.
3. Point the repo homepage and the Portal "Website" field at the live URL
   instead of the repository URL.
