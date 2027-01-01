"""Offline tests for OrbitPay.

Covers demo_tx.py argument/amount/memo validation and evidence format, the
index.html request lifecycle logic (validation, SEP-7, share links, arrival
matching, status machine, history/receipts and the in-page QR encoder, run
under Node when available), and static regression checks. No network, no
wallet, no stellar-sdk required.
"""

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import demo_tx  # noqa: E402

VALID_ADDR = "GBEVRPIPZFMVATJLJK4DCYKAXAMG3OGMCBZOGDPF5GPDAVC7U43RINJL"
TX_HASH = "0d84b41804c776b559bcee264e06035f2b3d49754fb74022441e4273c5c2b619"


class ValidateAmountTest(unittest.TestCase):
    def test_valid_amounts_are_normalised_to_7_decimals(self):
        self.assertEqual(demo_tx.validate_amount("1"), "1.0000000")
        self.assertEqual(demo_tx.validate_amount("2.5"), "2.5000000")
        self.assertEqual(demo_tx.validate_amount("0.0000001"), "0.0000001")
        self.assertEqual(demo_tx.validate_amount(" 10 "), "10.0000000")

    def test_invalid_amounts_raise(self):
        for bad in ("", "0", "0.0000000", "-1", "abc", "1.00000001", "1e3", ".5", "1."):
            with self.subTest(amount=bad):
                with self.assertRaises(ValueError):
                    demo_tx.validate_amount(bad)

    def test_amount_cap_is_int64_stroops(self):
        # Signed 64-bit stroop maximum: exactly at the cap is valid...
        self.assertEqual(
            demo_tx.validate_amount("922337203685.4775807"), "922337203685.4775807"
        )
        # ...one stroop above it, and anything larger, is rejected.
        for bad in ("922337203685.4775808", "922337203686", "99999999999999999999"):
            with self.subTest(amount=bad):
                with self.assertRaises(ValueError):
                    demo_tx.validate_amount(bad)


class ValidateMemoTest(unittest.TestCase):
    def test_valid_memos(self):
        self.assertEqual(demo_tx.validate_memo("OrbitPay demo"), "OrbitPay demo")
        self.assertEqual(demo_tx.validate_memo(""), "")
        self.assertEqual(demo_tx.validate_memo("x" * 28), "x" * 28)

    def test_too_long_memo_raises_by_bytes_not_chars(self):
        with self.assertRaises(ValueError):
            demo_tx.validate_memo("x" * 29)
        with self.assertRaises(ValueError):  # 10 chars, 30 UTF-8 bytes
            demo_tx.validate_memo("€" * 10)


class ParseArgsTest(unittest.TestCase):
    def test_defaults_match_the_recorded_demo(self):
        args = demo_tx.parse_args([])
        self.assertEqual(args.amount, "1.0000000")
        self.assertEqual(args.memo, "OrbitPay demo")
        self.assertTrue(args.evidence_out.endswith("evidence.json"))

    def test_custom_args(self):
        args = demo_tx.parse_args(
            ["--amount", "2.5", "--memo", "hi", "--evidence-out", "/tmp/e.json"]
        )
        self.assertEqual(args.amount, "2.5000000")
        self.assertEqual(args.memo, "hi")
        self.assertEqual(args.evidence_out, "/tmp/e.json")

    def test_invalid_args_exit_with_error(self):
        for argv in (["--amount", "0"], ["--amount", "abc"], ["--memo", "x" * 29]):
            with self.subTest(argv=argv):
                with self.assertRaises(SystemExit) as ctx:
                    demo_tx.parse_args(argv)
                self.assertNotEqual(ctx.exception.code, 0)


class BuildEvidenceTest(unittest.TestCase):
    def test_evidence_shape_and_explorer_link(self):
        ev = demo_tx.build_evidence(
            VALID_ADDR, VALID_ADDR, "1.0000000", "OrbitPay demo", TX_HASH, 6335225
        )
        self.assertEqual(ev["network"], "testnet")
        self.assertEqual(ev["amount"], "1 XLM")
        self.assertEqual(ev["memo"], "OrbitPay demo")
        self.assertEqual(ev["tx_hash"], TX_HASH)
        self.assertEqual(ev["ledger"], 6335225)
        self.assertEqual(
            ev["explorer"],
            f"https://stellar.expert/explorer/testnet/tx/{TX_HASH}",
        )

    def test_fractional_amount_formatting(self):
        ev = demo_tx.build_evidence("a", "b", "2.5000000", "m", "h", 1)
        self.assertEqual(ev["amount"], "2.5 XLM")


class EvidenceFileTest(unittest.TestCase):
    def test_recorded_evidence_is_unchanged(self):
        ev = json.loads((ROOT / "evidence.json").read_text(encoding="utf-8"))
        self.assertEqual(ev["tx_hash"], TX_HASH)
        self.assertEqual(ev["ledger"], 6335225)
        self.assertEqual(ev["memo"], "OrbitPay demo")
        self.assertEqual(ev["amount"], "1 XLM")
        self.assertEqual(ev["sender"], VALID_ADDR)


class StaticRegressionTest(unittest.TestCase):
    def test_demo_tx_has_no_local_path_hack(self):
        src = (ROOT / "demo_tx.py").read_text(encoding="utf-8")
        self.assertNotIn("/tmp/stellar_lib", src)
        self.assertNotIn("sys.path.insert", src)

    def test_requirements_and_license_exist(self):
        self.assertIn(
            "stellar-sdk", (ROOT / "requirements.txt").read_text(encoding="utf-8")
        )
        license_text = (ROOT / "LICENSE").read_text(encoding="utf-8")
        self.assertIn("MIT License", license_text)
        self.assertIn("Permission is hereby granted", license_text)

    def test_readme_has_no_internal_todo_and_current_deadline(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("2027-01-01 17:00 UTC", readme)
        for internal in ("Remaining before submit",):
            self.assertNotIn(internal, readme)
        self.assertIn(TX_HASH, readme)
        # README must describe the shipped lifecycle features.
        for feature in ("SEP-7", "QR", "Pending", "Partial", "Pay in wallet",
                        "localStorage", "receipt"):
            self.assertIn(feature, readme)

    def test_readme_evidence_and_sep7_present(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn(TX_HASH, readme)
        self.assertIn("SEP-7", readme)

    def test_index_html_lifecycle_features_present_and_offline(self):
        html = (ROOT / "index.html").read_text(encoding="utf-8")
        for marker in (
            "validateAddress",
            "validateAmount",
            "validateMemo",
            "validateAsset",
            "buildSep7Uri",
            "parseSep7Uri",
            "buildShareUrl",
            "parseRequestParams",
            "matchPayment",
            "contributionPayment",
            "aggregatePayments",
            "collectPaymentRecords",
            "paymentsPageUrl",
            "MAX_STROOPS",
            "nextStatus",
            'id="payInWallet"',  # Pay in wallet SEP-7 CTA
            "Pay in wallet",
            'id="copySep7Cta"',  # copy-URI fallback next to the CTA
            "no wallet on this device handles",  # wallet-not-installed fallback
            'id="shareFileWarn"',  # file:// share-link warning
            ".pill.partial",
            "qrEncode",
            "drawQr",
            "localStorage",
            "navigator.clipboard",
            "execCommand('copy')",  # clipboard fallback
            "Account not found on Stellar testnet",  # 404 error message
            "setInterval(checkOnce, 10000)",  # arrival polling
            "horizon-testnet.stellar.org",
            "TESTNET ONLY",
            'id="amount"',  # amount is an input, not hardcoded
            'id="assetCode"',
            'id="memoType"',
            'id="qr"',
        ):
            self.assertIn(marker, html)
        self.assertNotIn("&amount=1&memo=OrbitPay", html)  # old hardcoded link
        # Fully static/offline: no external scripts, styles or CDN assets.
        self.assertNotIn("<script src", html)
        self.assertNotIn("<link", html)
        self.assertNotIn('src="http', html)
        self.assertNotIn("url(http", html)


NODE_PREAMBLE = r"""
const fs = require('fs');
const assert = require('assert');
const html = fs.readFileSync(process.argv[2], 'utf8');
const script = html.match(/<script>([\s\S]*?)<\/script>/)[1];
const m = { exports: {} };
new Function('module', 'exports', script)(m, m.exports);
const E = m.exports;
const DEST = 'GAY3PWXXGN46T4ZTFD2UWMULO4QKYHLL7G6THS6NZM2NOT3UPJHKATUL';
const SEND = 'GBEVRPIPZFMVATJLJK4DCYKAXAMG3OGMCBZOGDPF5GPDAVC7U43RINJL';
const HASH = '0d84b41804c776b559bcee264e06035f2b3d49754fb74022441e4273c5c2b619';
"""


@unittest.skipUnless(shutil.which("node"), "node not available")
class NodeLogicTest(unittest.TestCase):
    """Run the page's pure helpers under Node with real assertions."""

    def run_node(self, body):
        with tempfile.NamedTemporaryFile(
            "w", suffix=".js", delete=False, encoding="utf-8"
        ) as fh:
            fh.write(NODE_PREAMBLE + body)
            harness = fh.name
        result = subprocess.run(
            ["node", harness, str(ROOT / "index.html")],
            capture_output=True,
            text=True,
            timeout=60,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("all assertions passed", result.stdout)

    def test_validation_and_sep7(self):
        self.run_node(r"""
// --- address: format + StrKey checksum (both recorded demo addresses) ---
assert.strictEqual(E.validateAddress(DEST).ok, true);
assert.strictEqual(E.validateAddress(SEND).ok, true);
assert.strictEqual(E.validateAddress('  ' + DEST + ' ').value, DEST);
assert.strictEqual(E.validateAddress('').ok, false);
assert.strictEqual(E.validateAddress('GABC').ok, false);
assert.strictEqual(E.validateAddress(DEST.toLowerCase()).ok, false);
assert.strictEqual(E.validateAddress('S' + DEST.slice(1)).ok, false);
// One mistyped character must fail the checksum, not sail through.
const mutated = DEST.slice(0, 20) + (DEST[20] === 'A' ? 'B' : 'A') + DEST.slice(21);
assert.strictEqual(E.validateAddress(mutated).ok, false);
assert.match(E.validateAddress(mutated).error, /checksum/);

// --- amount: exact stroops, normalisation ---
assert.strictEqual(E.validateAmount('2.500').value, '2.5');
assert.strictEqual(E.validateAmount('0.0000001').ok, true);
assert.strictEqual(E.amountToStroops('1.0000000'), 10000000n);
assert.strictEqual(E.amountToStroops('0.0000001'), 1n);
for (const bad of ['', '0', '-1', 'abc', '1.00000001', '1e3', '.5', '1.']) {
  assert.strictEqual(E.validateAmount(bad).ok, false, 'amount ' + bad);
}
// Amount cap: signed 64-bit stroops. At the cap valid, one stroop over not.
assert.strictEqual(E.MAX_AMOUNT, '922337203685.4775807');
assert.strictEqual(E.validateAmount(E.MAX_AMOUNT).ok, true);
assert.strictEqual(E.validateAmount('922337203685.4775808').ok, false);
assert.match(E.validateAmount('922337203686').error, /Stellar maximum/);
assert.strictEqual(E.validateAmount('99999999999999999999').ok, false);
assert.strictEqual(E.stroopsToAmount(E.MAX_STROOPS), E.MAX_AMOUNT);
assert.strictEqual(E.stroopsToAmount(0n), '0');
// The cap also applies through whole-request / SEP-7 / share-link validation.
assert.strictEqual(E.validateRequest({ destination: DEST,
  amount: '922337203685.4775808' }).field, 'amount');
assert.strictEqual(E.parseSep7Uri('web+stellar:pay?destination=' + DEST +
  '&amount=922337203686').ok, false);

// --- asset: native XLM vs custom code+issuer ---
assert.deepStrictEqual(
  (({ ok, code, issuer, native }) => [ok, code, issuer, native])(E.validateAsset('', '')),
  [true, 'XLM', null, true]);
assert.strictEqual(E.validateAsset('USDC', SEND).native, false);
assert.strictEqual(E.validateAsset('USDC', '').ok, false);       // issuer required
assert.strictEqual(E.validateAsset('TOOLONGCODE13', SEND).ok, false);
assert.strictEqual(E.validateAsset('US DC', SEND).ok, false);
assert.strictEqual(E.validateAsset('USDC', 'GABC').ok, false);   // bad issuer
assert.strictEqual(E.validateAsset('XLM', SEND).native, false);  // issued XLM != native

// --- memo: text bytes / id uint64 / hash 32 bytes ---
assert.strictEqual(E.validateMemo('OrbitPay', 'text').value, 'OrbitPay');
assert.strictEqual(E.validateMemo('x'.repeat(29), 'text').ok, false);
assert.strictEqual(E.validateMemo('€'.repeat(10), 'text').ok, false);
assert.strictEqual(E.validateMemo('', 'text').type, null);
assert.strictEqual(E.validateMemo('00042', 'id').value, '42');
assert.strictEqual(E.validateMemo('18446744073709551615', 'id').ok, true);
assert.strictEqual(E.validateMemo('18446744073709551616', 'id').ok, false);
assert.strictEqual(E.validateMemo('-1', 'id').ok, false);
assert.strictEqual(E.validateMemo('4.2', 'id').ok, false);
// Hash memo: 64 hex -> canonical base64 (32 zero bytes is a known vector).
const zeroHash = E.validateMemo('00'.repeat(32), 'hash');
assert.strictEqual(zeroHash.value, 'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=');
assert.strictEqual(E.validateMemo(zeroHash.value, 'hash').value, zeroHash.value);
assert.strictEqual(E.validateMemo('abcd', 'hash').ok, false);
assert.strictEqual(E.validateMemo('zz'.repeat(32), 'hash').ok, false);
assert.strictEqual(E.validateMemo('x', 'return').ok, false);

// --- whole-request validation reports the failing field ---
const good = E.validateRequest({ destination: DEST, amount: '2.5', assetCode: 'XLM',
  assetIssuer: '', memo: 'hi there', memoType: 'text', msg: 'thanks & welcome',
  createdAt: 1000, expiresAt: 4600 });
assert.strictEqual(good.ok, true);
assert.strictEqual(E.validateRequest({ destination: 'GABC', amount: '1' }).field, 'dest');
assert.strictEqual(E.validateRequest({ destination: DEST, amount: '0' }).field, 'amount');
assert.strictEqual(E.validateRequest({ destination: DEST, amount: '1',
  assetCode: 'USDC', assetIssuer: '' }).field, 'asset');
assert.strictEqual(E.validateRequest({ destination: DEST, amount: '1',
  memo: 'x'.repeat(29), memoType: 'text' }).field, 'memo');

// --- SEP-7 encoding: exact shape, percent-encoding, no issuer for XLM ---
const uri = E.buildSep7Uri(good.req);
assert.strictEqual(uri,
  'web+stellar:pay?destination=' + DEST +
  '&amount=2.5&network_passphrase=Test%20SDF%20Network%20%3B%20September%202015&memo=hi%20there&memo_type=MEMO_TEXT&msg=thanks%20%26%20welcome');
assert.ok(!uri.includes('asset_code')); // native XLM omits asset_code per SEP-7
assert.ok(!uri.includes('asset_issuer'));
const custom = E.validateRequest({ destination: DEST, amount: '10', assetCode: 'USDC',
  assetIssuer: SEND, memo: '42', memoType: 'id', msg: '' }).req;
assert.strictEqual(E.buildSep7Uri(custom),
  'web+stellar:pay?destination=' + DEST +
  '&amount=10&asset_code=USDC&asset_issuer=' + SEND + '&network_passphrase=Test%20SDF%20Network%20%3B%20September%202015&memo=42&memo_type=MEMO_ID');
const hashReq = E.validateRequest({ destination: DEST, amount: '1', assetCode: 'XLM',
  assetIssuer: '', memo: '00'.repeat(32), memoType: 'hash', msg: '' }).req;
assert.ok(E.buildSep7Uri(hashReq).includes('memo_type=MEMO_HASH'));
assert.ok(E.buildSep7Uri(hashReq).includes(encodeURIComponent(zeroHash.value)));

// --- SEP-7 parsing round-trips and rejects junk ---
const roundTrip = E.parseSep7Uri(uri);
assert.strictEqual(roundTrip.ok, true);
assert.deepStrictEqual(
  [roundTrip.req.destination, roundTrip.req.amount, roundTrip.req.memo,
   roundTrip.req.memoType, roundTrip.req.msg],
  [DEST, '2.5', 'hi there', 'text', 'thanks & welcome']);
assert.strictEqual(E.parseSep7Uri(uri.replace('web+', '')).ok, true);
assert.strictEqual(E.parseSep7Uri(E.buildSep7Uri(custom)).req.assetIssuer, SEND);
assert.strictEqual(E.parseSep7Uri('https://example.com').ok, false);
// Mainnet-passphrase URIs are rejected: OrbitPay is testnet-only.
assert.strictEqual(E.parseSep7Uri(uri.replace(encodeURIComponent(E.TESTNET_PASSPHRASE),
  encodeURIComponent('Public Global Stellar Network ; September 2015'))).ok, false);
assert.strictEqual(E.parseSep7Uri('web+stellar:pay?destination=' + DEST).ok, false);
assert.strictEqual(E.parseSep7Uri('web+stellar:pay?destination=GABC&amount=1').ok, false);
assert.strictEqual(E.parseSep7Uri('web+stellar:pay?destination=' + DEST +
  '&amount=1&memo=abc&memo_type=MEMO_RETURN').ok, false);

// --- share link: round-trip incl. asset/memo type/timestamps, file:// safe ---
const share = E.buildShareUrl('https://example.com', '/index.html', custom);
const parsedShare = E.parseRequestParams(share.slice(share.indexOf('?')));
assert.strictEqual(parsedShare.ok, true);
assert.deepStrictEqual(
  [parsedShare.req.destination, parsedShare.req.amount, parsedShare.req.assetCode,
   parsedShare.req.assetIssuer, parsedShare.req.memo, parsedShare.req.memoType],
  [DEST, '10', 'USDC', SEND, '42', 'id']);
const timed = E.buildShareUrl('https://example.com', '/index.html', good.req);
const parsedTimed = E.parseRequestParams(timed.slice(timed.indexOf('?')));
assert.deepStrictEqual([parsedTimed.req.createdAt, parsedTimed.req.expiresAt], [1000, 4600]);
// file:// origin is the string "null" and must not leak into the link.
const fileShare = E.buildShareUrl('null', '/home/user/index.html', good.req);
assert.ok(fileShare.startsWith('/home/user/index.html?to='));
// Legacy links from the first version still parse.
const legacy = E.parseRequestParams('?to=' + DEST + '&amount=1&memo=OrbitPay+demo');
assert.deepStrictEqual([legacy.ok, legacy.to, legacy.amount, legacy.memo],
  [true, DEST, '1', 'OrbitPay demo']);
assert.strictEqual(E.parseRequestParams('').present, false);
assert.strictEqual(E.parseRequestParams('?to=GABC&amount=1').ok, false);
assert.strictEqual(E.parseRequestParams('?to=' + DEST).ok, false);
assert.strictEqual(E.parseRequestParams('?to=' + DEST + '&amount=1&memo_type=nope').ok, false);
// Backwards-compatible helper.
assert.strictEqual(
  E.buildRequestUrl('https://example.com', '/index.html', DEST, '3', ''),
  'https://example.com/index.html?to=' + DEST + '&amount=3');

// --- tx hash validation ---
assert.strictEqual(E.validateTxHash(HASH.toUpperCase()).value, HASH);
assert.strictEqual(E.validateTxHash('xyz').ok, false);

console.log('validation/SEP-7/share: all assertions passed');
""")

    def test_arrival_matching_and_status(self):
        self.run_node(r"""
const T0 = Math.floor(Date.parse('2026-12-20T00:00:00Z') / 1000);
function req(extra) {
  return Object.assign({ destination: DEST, amount: '1', assetCode: 'XLM',
    assetIssuer: null, memo: 'OrbitPay demo', memoType: 'text', msg: '',
    createdAt: T0, expiresAt: null }, extra || {});
}
function payment(extra) {
  return Object.assign({ type: 'payment', from: SEND, to: DEST,
    amount: '1.0000000', asset_type: 'native', transaction_hash: HASH,
    created_at: '2026-12-20T01:00:00Z' }, extra || {});
}
const tx = { memo_type: 'text', memo: 'OrbitPay demo' };

// Exact match: destination + amount + asset + memo, after request creation.
const match = E.matchPayment(req(), payment(), tx);
assert.strictEqual(match.hash, HASH);
assert.strictEqual(match.from, SEND);
assert.strictEqual(match.amount, '1');
assert.strictEqual(match.late, false);
assert.ok(match.explorer.endsWith('/tx/' + HASH));

// A single overpayment covers the request and is flagged as overpaid;
// a single partial instalment alone is not a full match.
const over = E.matchPayment(req(), payment({ amount: '2.0000000' }), tx);
assert.strictEqual(over.overpaid, true);
assert.strictEqual(over.overpaidAmount, '1');
assert.strictEqual(match.overpaid, false);
assert.strictEqual(E.matchPayment(req(), payment({ amount: '0.4000000' }), tx), null);
assert.ok(E.contributionPayment(req(), payment({ amount: '0.4000000' }), tx));
// Each mismatch dimension independently blocks the match.
assert.strictEqual(E.matchPayment(req(), payment({ to: SEND }), tx), null);
assert.strictEqual(E.matchPayment(req(), payment(), { memo_type: 'text', memo: 'other' }), null);
assert.strictEqual(E.matchPayment(req(), payment(), null), null); // memo unverified
assert.strictEqual(E.matchPayment(req(), payment({ type: 'account_merge' }), tx), null);
// A payment from before the request was created must not count.
assert.strictEqual(E.matchPayment(req(),
  payment({ created_at: '2026-12-19T23:59:59Z' }), tx), null);
// ...but with no start time (recorded demo), the historical payment matches.
assert.ok(E.matchPayment(req({ createdAt: null }),
  payment({ created_at: '2026-12-19T23:59:59Z' }), tx));
// No memo requested: destination+amount+asset alone decide.
assert.ok(E.matchPayment(req({ memo: '', memoType: null }), payment(), null));

// Custom asset must match code AND issuer; native never matches custom.
const customReq = req({ amount: '10', assetCode: 'USDC', assetIssuer: SEND,
                        memo: '', memoType: null });
const customPay = payment({ amount: '10.0000000', asset_type: 'credit_alphanum4',
                            asset_code: 'USDC', asset_issuer: SEND });
assert.ok(E.matchPayment(customReq, customPay, null));
assert.strictEqual(E.matchPayment(customReq,
  Object.assign({}, customPay, { asset_issuer: DEST }), null), null);
assert.strictEqual(E.matchPayment(customReq,
  payment({ amount: '10.0000000' }), null), null);
assert.strictEqual(E.matchPayment(req({ memo: '', memoType: null }), customPay, null), null);

// ID and hash memos match against the transaction record's encoding.
const idReq = req({ memo: '42', memoType: 'id' });
assert.ok(E.matchPayment(idReq, payment(), { memo_type: 'id', memo: '42' }));
assert.strictEqual(E.matchPayment(idReq, payment(), { memo_type: 'id', memo: '43' }), null);
assert.strictEqual(E.matchPayment(idReq, payment(), { memo_type: 'text', memo: '42' }), null);
const hashMemo = 'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=';
const hashReq = req({ memo: hashMemo, memoType: 'hash' });
assert.ok(E.matchPayment(hashReq, payment(), { memo_type: 'hash', memo: hashMemo }));
assert.strictEqual(E.matchPayment(hashReq, payment(),
  { memo_type: 'hash', memo: 'BBBB' + hashMemo.slice(4) }), null);

// Funding a brand-new account counts; path payments use destination fields.
const createAcct = { type: 'create_account', funder: SEND, account: DEST,
  starting_balance: '1.0000000', transaction_hash: HASH,
  created_at: '2026-12-20T01:00:00Z' };
assert.ok(E.matchPayment(req(), createAcct, tx));
const pathSend = { type: 'path_payment_strict_send', from: SEND, to: DEST,
  destination_amount: '1.0000000', destination_asset_type: 'native',
  transaction_hash: HASH, created_at: '2026-12-20T01:00:00Z' };
assert.ok(E.matchPayment(req(), pathSend, tx));

// Paid after expiry is still Paid, flagged late.
const late = E.matchPayment(req({ expiresAt: T0 + 60 }), payment(), tx);
assert.strictEqual(late.late, true);

// --- status state machine ---
assert.strictEqual(E.nextStatus('pending', req(), null, T0 + 10), 'pending');
assert.strictEqual(E.nextStatus('pending', req(), match, T0 + 10), 'paid');
assert.strictEqual(E.nextStatus('pending', req({ expiresAt: T0 + 60 }), null, T0 + 61), 'expired');
assert.strictEqual(E.nextStatus('expired', req({ expiresAt: T0 + 60 }), match, T0 + 61), 'paid');
assert.strictEqual(E.nextStatus('paid', req({ expiresAt: T0 + 60 }), null, T0 + 9999), 'paid');

// --- formatting ---
assert.strictEqual(E.formatBalance({ asset_type: 'native', balance: '9999.0000000' }), '9999 XLM');
assert.strictEqual(E.formatBalance({ asset_type: 'credit_alphanum4', asset_code: 'USDC',
  asset_issuer: SEND, balance: '2.5000000' }), '2.5 USDC (issued by GBEVRP\u2026INJL)');
assert.match(E.formatPaymentLine(payment(), DEST).text, /^Received \+1 XLM from GBEVRP/);
assert.match(E.formatPaymentLine(payment(), SEND).text, /^Sent −1 XLM to GAY3PW/);
assert.strictEqual(E.formatPaymentLine({ type: 'account_merge', transaction_hash: HASH }, DEST).text,
  'account merge');
const summary = E.formatTxSummary({ successful: true, ledger: 6335225,
  created_at: '2026-12-20T01:00:00Z', source_account: SEND, fee_charged: '100',
  operation_count: 1, memo_type: 'text', memo: 'OrbitPay demo' }).join('\n');
assert.match(summary, /Status: successful/);
assert.match(summary, /Fee charged: 0\.00001 XLM/);
assert.match(summary, /Memo \(text\): OrbitPay demo/);

// --- history upsert + receipt ---
const entry = id => ({ id: id, status: 'pending' });
let history = E.upsertHistory([], entry('a'), 50);
history = E.upsertHistory(history, entry('b'), 50);
history = E.upsertHistory(history, { id: 'a', status: 'paid' }, 50);
assert.deepStrictEqual(history.map(e => e.id + ':' + e.status), ['a:paid', 'b:pending']);
assert.strictEqual(E.upsertHistory(history, entry('c'), 2).length, 2);
assert.strictEqual(E.requestId(req()), E.requestId(req()));
assert.notStrictEqual(E.requestId(req()), E.requestId(req({ amount: '2' })));
const receipt = E.makeReceipt(req(), 'paid', match, E.buildSep7Uri(req()),
                              '2026-12-31T00:00:00Z');
assert.strictEqual(receipt.network, 'stellar-testnet');
assert.strictEqual(receipt.payment.tx_hash, HASH);
assert.strictEqual(receipt.request.destination, DEST);
assert.ok(receipt.sep7_uri.startsWith('web+stellar:pay?'));
assert.strictEqual(E.makeReceipt(req(), 'pending', null, 'x', 't').payment, null);

console.log('matching/status/history: all assertions passed');
""")

    def test_partial_cumulative_and_overpay(self):
        self.run_node(r"""
const T0 = Math.floor(Date.parse('2026-12-20T00:00:00Z') / 1000);
const req = { destination: DEST, amount: '10', assetCode: 'XLM',
  assetIssuer: null, memo: 'OrbitPay demo', memoType: 'text', msg: '',
  createdAt: T0, expiresAt: null };
const tx = { memo_type: 'text', memo: 'OrbitPay demo' };
const H = n => String(n).padStart(64, '0');
function pay(n, amount, when, extra) {
  return Object.assign({ type: 'payment', from: SEND, to: DEST,
    amount: amount, asset_type: 'native', transaction_hash: H(n),
    created_at: when }, extra || {});
}
const contrib = (n, amount, when, extra, txRec) =>
  E.contributionPayment(req, pay(n, amount, when, extra), txRec || tx);

// Nothing received -> pending, zeroed totals.
let agg = E.aggregatePayments(req, []);
assert.deepStrictEqual([agg.status, agg.receivedAmount, agg.remainingAmount,
  agg.overpaid, agg.paymentCount], ['pending', '0', '10', false, 0]);

// One instalment -> Partial with exact remainder (stroop-exact, no floats).
const c1 = contrib(1, '3.3333333', '2026-12-20T01:00:00Z');
agg = E.aggregatePayments(req, [c1]);
assert.deepStrictEqual([agg.status, agg.receivedAmount, agg.remainingAmount],
  ['partial', '3.3333333', '6.6666667']);
assert.strictEqual(E.nextStatus('pending', req, agg, T0 + 10), 'partial');

// Instalments accumulate across senders/order to Paid exactly at the due sum.
const c2 = contrib(2, '6.6666667', '2026-12-20T02:00:00Z', { from: DEST });
agg = E.aggregatePayments(req, [c2, c1]); // out of order on purpose
assert.deepStrictEqual([agg.status, agg.receivedAmount, agg.remainingAmount,
  agg.overpaid, agg.paymentCount], ['paid', '10', '0', false, 2]);
assert.strictEqual(agg.hash, H(2)); // completing payment anchors the receipt
assert.deepStrictEqual(agg.payments.map(p => p.hash), [H(1), H(2)]); // chronological
assert.strictEqual(E.nextStatus('partial', req, agg, T0 + 10), 'paid');

// The same transaction is never counted twice, however often it is re-scanned.
agg = E.aggregatePayments(req, [c1, c1, contrib(1, '3.3333333', '2026-12-20T01:00:00Z')]);
assert.deepStrictEqual([agg.status, agg.receivedAmount, agg.paymentCount],
  ['partial', '3.3333333', 1]);

// Overpayment by instalments: Paid + overpaid amount labelled.
const c3 = contrib(3, '8.0000000', '2026-12-20T03:00:00Z');
agg = E.aggregatePayments(req, [c1, c3]);
assert.deepStrictEqual([agg.status, agg.receivedAmount, agg.overpaid,
  agg.overpaidAmount, agg.remainingAmount],
  ['paid', '11.3333333', true, '1.3333333', '0']);

// Wrong memo / wrong asset / pre-request instalments never contribute.
assert.strictEqual(contrib(4, '5.0000000', '2026-12-20T01:00:00Z', null,
  { memo_type: 'text', memo: 'other' }), null);
assert.strictEqual(contrib(5, '5.0000000', '2026-12-20T01:00:00Z',
  { asset_type: 'credit_alphanum4', asset_code: 'USDC', asset_issuer: SEND }), null);
assert.strictEqual(contrib(6, '5.0000000', '2026-12-19T23:00:00Z'), null);
assert.strictEqual(contrib(7, '5.0000000', '2026-12-20T01:00:00Z', { to: SEND }), null);

// Custom-asset instalments accumulate only for the exact code+issuer.
const customReq = Object.assign({}, req, { assetCode: 'USDC', assetIssuer: SEND });
const customPay = (n, amount, issuer) => E.contributionPayment(customReq,
  pay(n, amount, '2026-12-20T01:00:00Z',
    { asset_type: 'credit_alphanum4', asset_code: 'USDC', asset_issuer: issuer }), tx);
agg = E.aggregatePayments(customReq,
  [customPay(8, '4.0000000', SEND), customPay(9, '6.0000000', SEND),
   customPay(10, '6.0000000', DEST)]);
assert.deepStrictEqual([agg.status, agg.receivedAmount, agg.paymentCount],
  ['paid', '10', 2]);

// Expiry: partial past expiry reads Expired; a late top-up still flips Paid.
const expReq = Object.assign({}, req, { expiresAt: T0 + 3600 });
const partialAgg = E.aggregatePayments(expReq, [c1]);
assert.strictEqual(E.nextStatus('partial', expReq, partialAgg, T0 + 3601), 'expired');
const lateAgg = E.aggregatePayments(expReq,
  [c1, E.contributionPayment(expReq, pay(11, '7.0000000', '2026-12-20T05:00:00Z'), tx)]);
assert.strictEqual(lateAgg.status, 'paid');
assert.strictEqual(lateAgg.late, true);
assert.strictEqual(E.nextStatus('expired', expReq, lateAgg, T0 + 99999), 'paid');

// Receipt carries every instalment plus cumulative totals.
const receipt = E.makeReceipt(req, 'paid', agg, E.buildSep7Uri(req), 't');
assert.strictEqual(receipt.received_amount, '10');
assert.strictEqual(receipt.remaining_amount, '0');
assert.strictEqual(receipt.overpaid_amount, '0');
assert.strictEqual(receipt.payments.length, 2);
assert.strictEqual(receipt.payment.tx_hash, agg.hash);

console.log('partial/cumulative/overpay: all assertions passed');
""")

    def test_pagination_cursor_collection(self):
        self.run_node(r"""
const T0 = Math.floor(Date.parse('2026-12-20T00:00:00Z') / 1000);
const req = { destination: DEST, amount: '10', assetCode: 'XLM',
  assetIssuer: null, memo: '', memoType: null, msg: '',
  createdAt: T0, expiresAt: null };
const rec = (id, when) => ({ id: 'r' + id, paging_token: 'pt' + id,
  type: 'payment', from: SEND, to: DEST, amount: '1.0000000',
  asset_type: 'native', transaction_hash: String(id).padStart(64, '0'),
  created_at: when });
const page = (records, nextCursor) => ({ status: 200, ok: true, json: {
  _embedded: { records: records },
  _links: { next: { href: 'https://horizon-testnet.stellar.org/x?cursor=' +
    nextCursor + '&limit=200&order=desc' } } } });

// URL shape: Horizon max page size, cursor only when paging.
assert.ok(E.paymentsPageUrl(DEST, null).endsWith('/payments?limit=200&order=desc'));
assert.ok(E.paymentsPageUrl(DEST, 'abc/123').includes('cursor=abc%2F123'));
assert.strictEqual(E.PAYMENTS_PAGE_LIMIT, 200);

// Three pages via cursor: all records collected, cursors followed in order,
// overlapping duplicate record across pages deduped.
(async () => {
  const urls = [];
  const pages = {
    '': page([rec(3, '2026-12-20T03:00:00Z'), rec(2, '2026-12-20T02:00:00Z')], 'c2'),
    'c2': page([rec(2, '2026-12-20T02:00:00Z'), rec(1, '2026-12-20T01:00:00Z')], 'c3'),
    'c3': { status: 200, ok: true, json: { _embedded: { records: [] },
      _links: { next: { href: 'https://x/?cursor=c4' } } } }
  };
  const fetchPage = async url => {
    urls.push(url);
    const m = url.match(/cursor=([^&]+)/);
    return pages[m ? decodeURIComponent(m[1]) : ''];
  };
  let scan = await E.collectPaymentRecords(fetchPage, req);
  assert.deepStrictEqual(scan.records.map(r => r.id), ['r3', 'r2', 'r1']);
  assert.deepStrictEqual([scan.pages, scan.scanned, scan.truncated, scan.notFound],
    [3, 3, false, false]);
  assert.ok(urls[1].includes('cursor=c2') && urls[2].includes('cursor=c3'));

  // A page entirely older than the request stops paging (no wasted pages,
  // and the true instalment behind many newer records is still reached).
  let calls = 0;
  const fetchOld = async () => { calls++;
    return page([rec(9, '2026-12-20T01:00:00Z'),
                 rec(8, '2026-12-19T23:00:00Z')], 'older'); };
  scan = await E.collectPaymentRecords(fetchOld, req);
  assert.strictEqual(calls, 1);
  assert.strictEqual(scan.truncated, false);

  // Page cap: truncation is reported, never silent.
  let n = 0;
  const fetchEndless = async () => { n++;
    return page([rec(100 + n, '2026-12-20T04:00:00Z')], 'cur' + n); };
  scan = await E.collectPaymentRecords(fetchEndless, req, 3);
  assert.deepStrictEqual([scan.pages, scan.scanned, scan.truncated], [3, 3, true]);

  // A repeating cursor cannot loop forever.
  const fetchLoop = async () => page([rec(7, '2026-12-20T04:00:00Z')], 'same');
  scan = await E.collectPaymentRecords(fetchLoop, req);
  assert.strictEqual(scan.pages, 2);

  // 404 on the first page = account does not exist yet, not an error.
  scan = await E.collectPaymentRecords(
    async () => ({ status: 404, ok: false, json: null }), req);
  assert.deepStrictEqual([scan.notFound, scan.records.length], [true, 0]);

  // Other Horizon errors propagate so tracking can retry.
  await assert.rejects(
    E.collectPaymentRecords(async () => ({ status: 500, ok: false, json: null }), req),
    /HTTP 500/);

  // nextPaymentsCursor: link cursor wins; full page falls back to paging_token.
  assert.strictEqual(E.nextPaymentsCursor(pages[''].json, pages[''].json._embedded.records), 'c2');
  const full = Array.from({ length: 200 }, (_, i) => rec(i, '2026-12-20T04:00:00Z'));
  assert.strictEqual(E.nextPaymentsCursor({}, full), 'pt199');
  assert.strictEqual(E.nextPaymentsCursor({}, full.slice(0, 3)), null);
  assert.strictEqual(E.nextPaymentsCursor({}, []), null);

  console.log('pagination/cursor: all assertions passed');
})().catch(e => { console.error(e); process.exit(1); });
""")

    def test_qr_encoder_decodes_back(self):
        # Verify the in-page QR encoder by decoding its output: format bits,
        # data-module count, Reed-Solomon ECC per block, and payload bytes.
        self.run_node(r"""
function decodeCheck(text) {
  const qr = E.qrEncode(text);
  assert.ok(qr, 'encodes: ' + text.slice(0, 30));
  const { size, modules, reserved, version } = qr;
  assert.strictEqual(size, version * 4 + 17);
  // Finder patterns: dark corners, light separators.
  assert.strictEqual(modules[0][0], true);
  assert.strictEqual(modules[0][size - 1], true);
  assert.strictEqual(modules[size - 1][0], true);
  assert.strictEqual(modules[7][7], false);
  assert.strictEqual(modules[size - 8][8], true); // dark module
  // Format bits must read (level M, mask 0).
  let fmt = 0;
  const bit = (x, y, i) => { if (modules[y][x]) fmt |= 1 << i; };
  for (let i = 0; i <= 5; i++) bit(8, i, i);
  bit(8, 7, 6); bit(8, 8, 7); bit(7, 8, 8);
  for (let i = 9; i < 15; i++) bit(14 - i, 8, i);
  assert.strictEqual(fmt.toString(2).padStart(15, '0'), '101010000010010');
  // Extract data modules in zigzag order and unmask (mask 0).
  const bits = [];
  for (let right = size - 1; right >= 1; right -= 2) {
    if (right === 6) right = 5;
    for (let vert = 0; vert < size; vert++) {
      for (let j = 0; j < 2; j++) {
        const x = right - j;
        const y = ((right + 1) & 2) === 0 ? size - 1 - vert : vert;
        if (reserved[y][x]) continue;
        let dark = modules[y][x];
        if ((x + y) % 2 === 0) dark = !dark;
        bits.push(dark ? 1 : 0);
      }
    }
  }
  const [eccPer, groups, , remainder] = E._qr.table[version];
  const totalCw = groups.reduce((sum, g) => sum + g[0] * (g[1] + eccPer), 0);
  assert.strictEqual(bits.length, totalCw * 8 + remainder, 'module count v' + version);
  const cw = [];
  for (let i = 0; i < totalCw; i++) {
    let v = 0;
    for (let k = 0; k < 8; k++) v = (v << 1) | bits[i * 8 + k];
    cw.push(v);
  }
  // Deinterleave blocks and verify Reed-Solomon ECC for each.
  const blocks = [];
  for (const [count, blockSize] of groups) {
    for (let i = 0; i < count; i++) {
      blocks.push({ data: new Array(blockSize), ecc: new Array(eccPer) });
    }
  }
  let p = 0;
  const maxData = Math.max.apply(null, blocks.map(b => b.data.length));
  for (let i = 0; i < maxData; i++) {
    for (const b of blocks) if (i < b.data.length) b.data[i] = cw[p++];
  }
  for (let i = 0; i < eccPer; i++) for (const b of blocks) b.ecc[i] = cw[p++];
  const divisor = E._qr.rsDivisor(eccPer);
  for (const b of blocks) {
    assert.deepStrictEqual(E._qr.rsRemainder(b.data, divisor), b.ecc, 'RS ECC');
  }
  // Parse the byte-mode payload back out.
  const dbits = [];
  for (const c of blocks.flatMap(b => b.data)) {
    for (let i = 7; i >= 0; i--) dbits.push((c >>> i) & 1);
  }
  const take = n => { let v = 0; for (let i = 0; i < n; i++) v = (v << 1) | dbits.shift(); return v; };
  assert.strictEqual(take(4), 0x4, 'byte mode indicator');
  const length = take(version < 10 ? 8 : 16);
  const bytes = [];
  for (let i = 0; i < length; i++) bytes.push(take(8));
  assert.strictEqual(Buffer.from(bytes).toString('utf8'), text, 'payload round-trip');
  return qr;
}

decodeCheck('HELLO');
decodeCheck('z'.repeat(14));   // version 1-M capacity boundary
assert.strictEqual(E.qrEncode('z'.repeat(14)).version, 1);
assert.strictEqual(E.qrEncode('z'.repeat(15)).version, 2);
decodeCheck('y'.repeat(100));
decodeCheck('memo € test');    // multi-byte UTF-8
const sep7 = 'web+stellar:pay?destination=' + DEST +
  '&amount=1&asset_code=XLM&memo=OrbitPay%20demo&memo_type=MEMO_TEXT';
decodeCheck(sep7);
decodeCheck('x'.repeat(213));  // version 10-M maximum
assert.strictEqual(E.qrEncode('x'.repeat(213)).version, 10);
assert.strictEqual(E.qrEncode('x'.repeat(214)), null); // too long: caller warns
// Deterministic, and different payloads give different codes.
assert.deepStrictEqual(E.qrEncode(sep7).modules, E.qrEncode(sep7).modules);
assert.notDeepStrictEqual(E.qrEncode('HELLO').modules, E.qrEncode('WORLD').modules);

console.log('QR encoder: all assertions passed');
""")


    def test_auto_memo_all_types(self):
        # Regression: auto memo used to cover text only; ID/Hash left blank
        # produced no memo at all and matching degraded to address+asset.
        self.run_node(r"""
// Deterministic output from supplied bytes.
assert.strictEqual(E.generateAutoMemo('text', [0, 0, 0, 0, 0, 0]), 'OP-000000');
assert.match(E.generateAutoMemo('text', [9, 35, 36, 71, 200, 255]),
             /^OP-[0-9A-Z]{6}$/);
assert.strictEqual(E.generateAutoMemo('id', [0, 0, 0, 0, 0, 0, 0, 42]), '42');
assert.strictEqual(
  E.generateAutoMemo('id', [255, 255, 255, 255, 255, 255, 255, 255]),
  '18446744073709551615'); // uint64 maximum, still valid
assert.strictEqual(E.generateAutoMemo('id', [0, 0, 0, 0, 0, 0, 0, 0]), '1');
assert.strictEqual(
  E.generateAutoMemo('hash', Array.from({ length: 32 }, (_, i) => i)),
  '000102030405060708090a0b0c0d0e0f101112131415161718191a1b1c1d1e1f');
assert.strictEqual(E.generateAutoMemo('return', [1, 2, 3]), '');
assert.match(E.generateAutoMemo(), /^OP-[0-9A-Z]{6}$/); // default: text

// Random output (crypto-backed) always validates for its own type.
for (const type of ['text', 'id', 'hash']) {
  const memo = E.generateAutoMemo(type);
  const checked = E.validateMemo(memo, type);
  assert.strictEqual(checked.ok, true, type + ' auto memo validates: ' + memo);
  assert.strictEqual(checked.type, type);
}
assert.match(E.generateAutoMemo('text'), /^OP-[0-9A-Z]{6}$/);
const autoId = E.generateAutoMemo('id');
assert.ok(/^\d+$/.test(autoId) && BigInt(autoId) > 0n &&
          BigInt(autoId) <= 18446744073709551615n);
assert.match(E.generateAutoMemo('hash'), /^[0-9a-f]{64}$/);

// Auto memos flow into SEP-7 URIs with the right memo_type.
const idReq = E.validateRequest({ destination: DEST, amount: '1',
  assetCode: 'XLM', assetIssuer: '',
  memo: E.generateAutoMemo('id', [0, 0, 0, 0, 0, 0, 0, 42]),
  memoType: 'id', msg: '' }).req;
assert.ok(E.buildSep7Uri(idReq).includes('memo=42&memo_type=MEMO_ID'));
const hashReq = E.validateRequest({ destination: DEST, amount: '1',
  assetCode: 'XLM', assetIssuer: '',
  memo: E.generateAutoMemo('hash', new Array(32).fill(0)),
  memoType: 'hash', msg: '' }).req;
assert.ok(E.buildSep7Uri(hashReq).includes('memo_type=MEMO_HASH'));

console.log('auto memo all types: all assertions passed');
""")

    def test_dom_auto_memo_paid_controls_and_inflight(self):
        # Drive the real browser wiring against a stub DOM: blank-memo
        # generation for text/ID/hash, Paid hiding the pay CTA and
        # disabling Start tracking / Check now, and the in-flight guard.
        self.run_node(r"""
class StubEl {
  constructor(id) {
    this.id = id; this.value = ''; this.textContent = '';
    this.className = ''; this.hidden = false; this.disabled = false;
    this.style = {}; this.children = []; this.handlers = {};
    this.width = 232; this.height = 232;
  }
  addEventListener(type, fn) { (this.handlers[type] ||= []).push(fn); }
  // Dispatch even when disabled (a real browser would suppress the click)
  // so the handlers' own Paid/in-flight guards are exercised too; the
  // disabled flags themselves are asserted separately.
  click() { for (const fn of this.handlers.click || []) fn(); }
  append(...nodes) { this.children.push(...nodes); }
  appendChild(node) { this.children.push(node); return node; }
  replaceChildren(...nodes) { this.children = [...nodes]; }
  setAttribute(name, value) { this[name] = value; }
  focus() { this.focused = true; }
  scrollIntoView() {}
  getContext() { return { fillRect() {}, fillStyle: '' }; }
}
const registry = new Map();
for (const m of html.matchAll(/id="([^"]+)"/g)) {
  if (!registry.has(m[1])) registry.set(m[1], new StubEl(m[1]));
}
const byId = id => registry.get(id);
global.document = {
  getElementById: byId,
  createElement: tag => new StubEl(tag),
  createTextNode: text => ({ textContent: text }),
  body: new StubEl('body')
};
const store = new Map();
global.localStorage = {
  getItem: k => (store.has(k) ? store.get(k) : null),
  setItem: (k, v) => store.set(k, String(v))
};
global.location = { search: '', origin: 'https://example.com',
                    pathname: '/index.html', protocol: 'https:' };
Object.defineProperty(global, 'navigator', { value: {}, configurable: true });
global.window = { isSecureContext: true };
const realSetTimeout = setTimeout;
let timerId = 0;
global.setInterval = () => ++timerId; // no real polling in tests
global.clearInterval = () => {};
const fetches = [];
global.fetch = url => new Promise(resolve => fetches.push({ url, resolve }));
const flush = async () => {
  for (let i = 0; i < 20; i++) await Promise.resolve();
  await new Promise(r => realSetTimeout(r, 0));
};
let fetchIdx = 0;
async function resolveNextFetch(json) {
  await flush();
  assert.ok(fetches[fetchIdx], 'a fetch is pending to resolve');
  fetches[fetchIdx++].resolve(
    { status: 200, ok: true, json: async () => json });
  await flush();
}
const emptyPage = { _embedded: { records: [] }, _links: {} };

// Defaults mirroring the real page, then load the wiring.
byId('assetKind').value = 'native';
byId('memoType').value = 'text';
byId('amount').value = '1';
byId('dest').value = DEST;
const m2 = { exports: {} };
new Function('module', 'exports', script)(m2, m2.exports);

async function generate(memoType, memo) {
  byId('memoType').value = memoType;
  byId('memo').value = memo;
  byId('generate').click();
  await flush();
}

(async () => {
  // Blank text memo auto-generates; controls enabled while Pending.
  await generate('text', '');
  assert.match(byId('memo').value, /^OP-[0-9A-Z]{6}$/);
  assert.strictEqual(byId('statusPill').textContent, 'Pending');
  assert.strictEqual(byId('payCta').hidden, false);
  assert.strictEqual(byId('trackBtn').disabled, false);
  assert.strictEqual(byId('checkBtn').disabled, false);

  // In-flight guard: extra Check now clicks start no second fetch...
  assert.strictEqual(fetches.length, 1);
  byId('checkBtn').click();
  byId('checkBtn').click();
  await flush();
  assert.strictEqual(fetches.length, 1);
  await resolveNextFetch(emptyPage);
  // ...but once settled, Check now fetches again.
  byId('checkBtn').click();
  await flush();
  assert.strictEqual(fetches.length, 2);
  await resolveNextFetch(emptyPage);

  // Blank ID memo auto-generates a uint64 and reaches the SEP-7 URI.
  await generate('id', '');
  assert.ok(/^\d+$/.test(byId('memo').value));
  assert.ok(BigInt(byId('memo').value) > 0n);
  assert.ok(byId('sep7Out').value.includes(
    'memo=' + byId('memo').value + '&memo_type=MEMO_ID'));
  await resolveNextFetch(emptyPage);

  // Blank hash memo auto-generates 32 bytes of hex.
  await generate('hash', '');
  assert.match(byId('memo').value, /^[0-9a-f]{64}$/);
  assert.ok(byId('sep7Out').value.includes('memo_type=MEMO_HASH'));
  await resolveNextFetch(emptyPage);

  // A user-supplied memo is never overwritten.
  await generate('text', 'keep-me');
  assert.strictEqual(byId('memo').value, 'keep-me');
  await resolveNextFetch(emptyPage);

  // Paid: pay CTA hidden whole, tracking controls disabled, and the
  // handlers themselves refuse to fetch again.
  byId('checkBtn').click();
  await resolveNextFetch({ _embedded: { records: [{
    id: 'p1', type: 'payment', from: SEND, to: DEST,
    amount: '1.0000000', asset_type: 'native', transaction_hash: HASH,
    created_at: new Date(Date.now() + 2000).toISOString()
  }] }, _links: {} });
  await resolveNextFetch({ memo_type: 'text', memo: 'keep-me' });
  assert.ok(byId('statusPill').textContent.startsWith('Paid'));
  assert.strictEqual(byId('payCta').hidden, true);
  assert.strictEqual(byId('trackBtn').disabled, true);
  assert.strictEqual(byId('checkBtn').disabled, true);
  const settledFetches = fetches.length;
  byId('checkBtn').click();
  byId('trackBtn').click();
  await flush();
  assert.strictEqual(fetches.length, settledFetches);

  // A fresh request re-enables everything.
  await generate('text', '');
  assert.strictEqual(byId('statusPill').textContent, 'Pending');
  assert.strictEqual(byId('payCta').hidden, false);
  assert.strictEqual(byId('trackBtn').disabled, false);
  assert.strictEqual(byId('checkBtn').disabled, false);
  await resolveNextFetch(emptyPage);

  console.log('DOM auto-memo/Paid/in-flight: all assertions passed');
})().catch(e => { console.error(e); process.exit(1); });
""")


if __name__ == "__main__":
    unittest.main()
