# OrbitPay — Stellar Testnet Payment Requests

Built for Stellar Hacks: Full Orbit (DoraHacks, deadline 2027-01-01 17:00 UTC).

Repository: https://github.com/ZhangHaozhi-dev/stellar-orbitpay
Live demo: https://zhanghaozhi-dev.github.io/stellar-orbitpay/

OrbitPay covers the full life of a Stellar **testnet** payment request in one
static page — no wallet connection, no keys, no build step, no server:

1. **Create** a request: destination, amount, asset (native XLM or a custom
   asset code + issuer), memo (text / ID / hash) and an optional message and
   expiry. Addresses are validated including the StrKey checksum, amounts to
   7 decimal places and at most the Stellar maximum of 922337203685.4775807
   (signed 64-bit stroops — a larger request could never be paid), text memos
   to 28 bytes, ID memos to the uint64 range and hash memos to exactly
   32 bytes.
2. **Share** it as a standard SEP-7 URI
   (`web+stellar:pay?destination=…&amount=…&asset_code=…&memo=…&memo_type=…&msg=…`)
   that Stellar wallets can open, as a QR code generated locally by a QR
   encoder written for this page (byte mode, ECC level M, versions 1–10, no
   CDN — it works offline), or as an OrbitPay share link that reopens the
   request prefilled. Whoever opens the request gets a **Pay in wallet**
   button that hands the SEP-7 URI to their wallet app/extension, a
   copy-the-URI button next to it, and plain instructions for the
   no-wallet-registered case (paste the URI into a wallet, or scan the QR).
   Existing SEP-7 URIs can also be imported.
3. **Track arrival**: the page polls Horizon testnet every 10 seconds,
   following the payments cursor 200 records at a time (up to 10 pages per
   check, stopping once a page is entirely older than the request; hitting
   the page cap is reported on the page, never silent), and matches payments
   cumulatively by destination + asset, verifying the memo against each
   transaction record (Horizon payment records do not carry memos). Partial
   instalments add up: status moves Pending → Partial (received X / due Y,
   remainder shown, progress bar, every instalment listed) → Paid once the
   cumulative total reaches the requested amount, with any excess labelled
   as overpaid; or → Expired if the expiry passes first (a late top-up can
   still complete it, flagged as paid after expiry). Each transaction is
   counted once however often it is re-scanned, and payments that predate
   the request are ignored, so an old identical payment cannot mark a fresh
   request as paid.
4. **Look up** any testnet account (formatted balances + recent payments) or
   transaction hash (status, ledger, fee, memo, operations) without a wallet.
5. **History & receipts**: requests are kept in the browser's localStorage
   with their status, and a JSON receipt (request, SEP-7 URI, every matching
   instalment, received/remaining/overpaid totals) can be downloaded or
   copied.

This page can never move money — only the payer's own wallet can pay a
request. Testnet only; testnet XLM has no monetary value.

## Run the web app

Open `index.html` in a browser (static, no build, no keys, no fees), or serve
this folder:

```sh
python3 -m http.server
# then open http://localhost:8000/
```

Try it end to end without paying anything: choose **Load recorded demo
request**. That exact request (1 XLM, memo "OrbitPay demo") was already paid
on testnet, so tracking finds the historical payment and flips to Paid with
the real tx hash. **Use recorded demo tx** in the transaction lookup shows
the same payment from the other side.

## Run the on-chain demo

```sh
pip install -r requirements.txt
python3 demo_tx.py
```

This creates two friendbot-funded testnet accounts and sends 1 XLM with memo
"OrbitPay demo", printing the tx hash for stellar.expert/explorer/testnet
and writing the evidence to `evidence.json` next to the script. Amount, memo
and evidence path can be changed:

```sh
python3 demo_tx.py --amount 2.5 --memo "OrbitPay demo" --evidence-out evidence.json
```

Testnet only; secrets are generated in-memory and never saved.

## Tests

```sh
python3 -m unittest discover -s tests -v
```

The tests cover the demo script's argument/amount/memo validation (including
the int64-stroop amount cap) and evidence format, and the web app's address
checksum, amount/asset/memo validation, SEP-7 encoding and round-trip
parsing, share-link round-trips, arrival matching (including memo types,
custom assets, create-account funding, pre-request payments, cumulative
partial instalments with per-transaction dedupe, overpayment labelling and
the Pending/Partial/Paid/Expired state machine), cursor pagination of the
payments scan (multi-page collection, overlap dedupe, early stop, reported
truncation, 404/error handling), history/receipt handling, and the QR
encoder — which is verified by decoding
its output back (format bits, codeword count, Reed–Solomon ECC and payload
round-trip). They run offline and do not need stellar-sdk installed (the
Node.js checks are skipped if `node` is unavailable).

## On-chain evidence

Live testnet tx done and Horizon-verified 2026-12-20:
`0d84b41804c776b559bcee264e06035f2b3d49754fb74022441e4273c5c2b619`
(ledger 6335225). Evidence in `evidence.json`.

## Known limits

- Destination and issuer must be `G…` account addresses (no muxed `M…`
  addresses yet).
- Tracking scans up to 10 cursor pages of 200 payments (2,000 records) per
  check and says so on the page if that cap is hit; on an extremely busy
  account an instalment older than that window could be missed. One
  contribution is counted per transaction, so several payment operations to
  the same destination inside a single transaction count once.
- QR codes hold up to 213 bytes (version 10-M); longer SEP-7 URIs (e.g. a
  long `msg`) still work as links and the page says so.
- Paying a custom asset still requires the payer's wallet and trustlines;
  OrbitPay only creates and tracks the request.
- History lives in one browser's localStorage; there is no account or sync.

## Screenshots

![Create a payment request](screenshots/01-create-request.png)

![Share link, QR code and tracking](screenshots/02-share-qr-tracking.png)

![Recorded demo showing Paid status](screenshots/04-paid-recorded-demo.png)

![Mobile create form](screenshots/03-mobile-create.png)

License: MIT (see `LICENSE`).

## Why not just Laboratory or a wallet QR?

Stellar Laboratory and wallet apps can build a SEP-7 URI, but they stop
there: no shareable request page, no arrival tracking, no partial-instalment
accounting, no receipt. OrbitPay's difference is the full lifecycle in one
static page — create, share (SEP-7 + locally generated QR + share link),
cumulative Pending → Partial → Paid tracking with per-transaction memo
verification, and a downloadable receipt — with no wallet connection and no
keys, so anyone can issue and verify a request.

## Mainnet roadmap and safety model

This hackathon build is testnet-only by design: every SEP-7 URI carries the
testnet `network_passphrase`, tracking reads Horizon testnet, and importing a
mainnet-passphrase URI is rejected. The same code generalises to mainnet by
switching the Horizon endpoint and passphrase behind an explicit network
selector (never silently), plus: SEP-29 memo-required checks, muxed-address
support, trustline preflight for custom assets, and a confirmation screen
that restates destination/amount/memo before handing off to a wallet.
OrbitPay never holds keys or moves money on either network — only the
payer's own wallet can pay — which keeps the safety model identical.
Target users: hackathon/event organisers collecting testnet payments today,
and small merchants, creators and donation pages who need invoice-style
requests with instalment tracking tomorrow.
