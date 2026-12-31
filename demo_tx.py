#!/usr/bin/env python3
"""OrbitPay demo: send 1 XLM on Stellar testnet between two fresh accounts.

Creates two friendbot-funded testnet accounts, sends a payment with a text
memo, and writes the resulting evidence (tx hash, ledger, explorer link) as
JSON. Testnet only; secret keys are generated in memory and never saved.

Usage:
    pip install -r requirements.txt
    python3 demo_tx.py [--amount 1] [--memo "OrbitPay demo"]
                       [--evidence-out evidence.json]
"""

import argparse
import json
import re
import sys
import time
import urllib.error
import urllib.request
from decimal import Decimal, InvalidOperation
from pathlib import Path

HORIZON_TESTNET = "https://horizon-testnet.stellar.org"
FRIENDBOT = "https://friendbot.stellar.org"
EXPLORER_TX = "https://stellar.expert/explorer/testnet/tx/{tx_hash}"
DEFAULT_AMOUNT = "1"
DEFAULT_MEMO = "OrbitPay demo"
# Stellar amounts carry at most 7 decimal places; text memos at most 28 bytes.
AMOUNT_RE = re.compile(r"^\d+(\.\d{1,7})?$")
MAX_MEMO_BYTES = 28
# Stellar amounts are signed 64-bit stroop counts (1 unit = 10^7 stroops).
MAX_AMOUNT = Decimal("922337203685.4775807")


def validate_amount(value):
    """Return the amount as a 7-decimal string, or raise ValueError."""
    text = str(value).strip()
    if not AMOUNT_RE.match(text):
        raise ValueError(
            "amount must be a positive number with at most 7 decimal places, "
            f"got {value!r}"
        )
    try:
        amount = Decimal(text)
    except InvalidOperation:
        raise ValueError(f"amount is not a number: {value!r}") from None
    if amount <= 0:
        raise ValueError(f"amount must be greater than 0, got {value!r}")
    if amount > MAX_AMOUNT:
        raise ValueError(
            f"amount exceeds the Stellar maximum of {MAX_AMOUNT} "
            f"(signed 64-bit stroops), got {value!r}"
        )
    return f"{amount:.7f}"


def validate_memo(value):
    """Return the memo unchanged, or raise ValueError if it cannot fit."""
    text = str(value)
    if len(text.encode("utf-8")) > MAX_MEMO_BYTES:
        raise ValueError(
            f"memo must be at most {MAX_MEMO_BYTES} bytes when UTF-8 encoded, "
            f"got {len(text.encode('utf-8'))} bytes"
        )
    return text


def parse_args(argv=None):
    parser = argparse.ArgumentParser(
        description="Send a Stellar testnet payment between two "
        "friendbot-funded accounts and record the evidence as JSON."
    )
    parser.add_argument(
        "--amount",
        default=DEFAULT_AMOUNT,
        help=f"amount of XLM to send (default: {DEFAULT_AMOUNT})",
    )
    parser.add_argument(
        "--memo",
        default=DEFAULT_MEMO,
        help=f'text memo, max {MAX_MEMO_BYTES} bytes (default: "{DEFAULT_MEMO}")',
    )
    parser.add_argument(
        "--evidence-out",
        default=str(Path(__file__).resolve().parent / "evidence.json"),
        help="where to write the evidence JSON "
        "(default: evidence.json next to this script)",
    )
    args = parser.parse_args(argv)
    try:
        args.amount = validate_amount(args.amount)
        args.memo = validate_memo(args.memo)
    except ValueError as exc:
        parser.error(str(exc))
    return args


def build_evidence(sender, recipient, amount, memo, tx_hash, ledger):
    """Assemble the evidence record written after a successful payment."""
    return {
        "network": "testnet",
        "sender": sender,
        "recipient": recipient,
        "amount": f"{Decimal(amount):f} XLM" if "." not in str(amount)
        else f"{Decimal(amount).normalize():f} XLM",
        "memo": memo,
        "tx_hash": tx_hash,
        "ledger": ledger,
        "explorer": EXPLORER_TX.format(tx_hash=tx_hash),
    }


def fund_with_friendbot(public_key):
    req = urllib.request.Request(
        f"{FRIENDBOT}/?addr={public_key}", headers={"User-Agent": "Mozilla/5.0"}
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        return resp.status


def wait_for_transaction(tx_hash, attempts=3, delay=5):
    """Poll Horizon for a submitted transaction; return True if found."""
    for _ in range(attempts):
        time.sleep(delay)
        try:
            with urllib.request.urlopen(
                f"{HORIZON_TESTNET}/transactions/{tx_hash}", timeout=20
            ) as resp:
                if resp.status == 200:
                    return True
        except (urllib.error.URLError, OSError):
            continue
    return False


def main(argv=None):
    args = parse_args(argv)
    # Imported here so --help and the argument/validation logic work (and are
    # testable) without stellar-sdk installed.
    try:
        from stellar_sdk import Asset, Keypair, Network, Server, TransactionBuilder
    except ImportError:
        print(
            "stellar-sdk is not installed; run: pip install -r requirements.txt",
            file=sys.stderr,
        )
        return 1

    sender = Keypair.random()
    recipient = Keypair.random()
    print(sender.public_key, recipient.public_key, flush=True)
    for kp in (sender, recipient):
        print(fund_with_friendbot(kp.public_key), flush=True)

    server = Server(HORIZON_TESTNET)
    account = server.load_account(sender.public_key)
    tx = (
        TransactionBuilder(
            account, Network.TESTNET_NETWORK_PASSPHRASE, base_fee=100
        )
        .append_payment_op(recipient.public_key, Asset.native(), args.amount)
        .add_text_memo(args.memo)
        .set_timeout(120)
        .build()
    )
    tx.sign(sender)
    tx_hash = tx.hash().hex()
    print("hash", tx_hash, flush=True)
    try:
        resp = server.submit_transaction(tx)
    except Exception as exc:  # Horizon may still have accepted it; check.
        print("submit err", exc, file=sys.stderr)
        if wait_for_transaction(tx_hash):
            print("transaction found on Horizon:", tx_hash)
            return 0
        return 1

    print(resp["hash"], resp.get("ledger"))
    evidence = build_evidence(
        sender.public_key,
        recipient.public_key,
        args.amount,
        args.memo,
        resp["hash"],
        resp.get("ledger"),
    )
    Path(args.evidence_out).write_text(
        json.dumps(evidence, indent=2) + "\n", encoding="utf-8"
    )
    print("evidence written to", args.evidence_out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
