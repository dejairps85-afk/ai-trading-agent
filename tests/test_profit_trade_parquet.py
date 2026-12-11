import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from futures_lab.profit_trade_parquet import convert, read_trades, sha256

DAY = "2026-12-11"
SYMBOL = "WINZ26"
SAMPLE = """WINZ26;12/11/2026;09:30:01;buyer;188000.50;7;seller;RLP
WINZ26;12/11/2026;09:30:00;buyer;188000.50;2;seller;Seller
WINZ26;12/11/2026;09:30:00;buyer;188000.50;2;seller;Seller
WINZ26;12/11/2026;09:29:59;buyer;188000.50;3;seller;Buyer
WINZ26;12/11/2026;09:29:55;buyer;188000.50;4;seller;Auction
WINZ26;12/11/2026;09:29:30;buyer;188000.50;5;seller;Cross Trade
"""

class ProfitTradeTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        self.source = self.root / "sample.csv"
        self.output = self.root / "converted"
        self.source.write_text(SAMPLE, encoding="ascii")

    def convert(self, source=None, **options):
        source = source or self.source
        kwargs = dict(symbol=SYMBOL, session_date=DAY,
                      expected_sha256=sha256(source), synthetic=True)
        kwargs.update(options)
        return convert(source, self.output, **kwargs)

    def test_read_identical_trades_and_reject_increasing_time(self):
        from datetime import date
        parsed = list(read_trades(self.source, symbol=SYMBOL, day=date.fromisoformat(DAY)))
        self.assertEqual(len(parsed), 6)
        self.assertEqual(parsed[1], parsed[2])
        self.source.write_text("".join(reversed(SAMPLE.splitlines(keepends=True))), encoding="ascii")
        with self.assertRaisesRegex(ValueError, "descending"):
            list(read_trades(self.source, symbol=SYMBOL, day=date.fromisoformat(DAY)))

    def test_entitlement_and_checksum_refusal(self):
        with self.assertRaisesRegex(ValueError, "rights"):
            self.convert(synthetic=False)
        with self.assertRaisesRegex(ValueError, "SHA-256 mismatch"):
            self.convert(expected_sha256="0"*64)
        self.assertFalse(self.output.exists())

    @unittest.skipUnless(importlib.util.find_spec("pyarrow"), "Parquet tests require pyarrow")
    def test_parquet_and_aggregation(self):
        import pyarrow.parquet as pq
        from datetime import datetime
        from decimal import Decimal
        original_hash = sha256(self.source)
        report = self.convert()
        self.assertEqual(report["rows"], 6)
        self.assertEqual(report["bucket_rows"], {"1": 5, "5": 3, "10": 3, "30": 2})
        self.assertFalse(report["training_approved"])
        self.assertFalse(report["live_approved"])
        self.assertFalse(report["within_second_sequence_verified"])
        self.assertEqual(report["source_sha256"], sha256(self.source))
        self.assertEqual(original_hash, sha256(self.source))
        path = self.output / f"{SYMBOL}_{DAY}"
        trades = pq.read_table(path / "trades.parquet").to_pylist()
        self.assertEqual(trades[1], trades[2])
        self.assertEqual(trades[0]["price"], Decimal("188000.50"))
        before_midpoint, previous_half_minute = pq.read_table(path / "buckets_30s.parquet").to_pylist()
        self.assertEqual(before_midpoint["start_local"], datetime(2026, 12, 11, 9, 30, 0))
        self.assertEqual(before_midpoint["available_from_local"], datetime(2026, 12, 11, 9, 30, 30))
        self.assertEqual(before_midpoint["seller_count"], 2)
        self.assertEqual(before_midpoint["seller_quantity"], 4)
        self.assertEqual(before_midpoint["rlp_quantity"], 7)
        self.assertEqual(before_midpoint["buyer_count"], 0)
        self.assertEqual(previous_half_minute["buyer_quantity"], 3)
        self.assertEqual(previous_half_minute["auction_quantity"], 4)
        self.assertEqual(previous_half_minute["cross_trade_quantity"], 5)
        copy = self.root / "renamed.csv"
        copy.write_bytes(self.source.read_bytes())
        self.assertEqual(self.convert(copy)["status"], "already_imported")
        copy.write_text(SAMPLE.replace(";RLP", ";Buyer", 1), encoding="ascii")
        with self.assertRaisesRegex(ValueError, "competing"):
            self.convert(copy)
        (path / "buckets_1s.parquet").write_bytes(b"corrupt")
        with self.assertRaisesRegex(ValueError, "integrity"):
            self.convert()

    @unittest.skipUnless(importlib.util.find_spec("pyarrow"), "Parquet tests require pyarrow")
    def test_cli_rejects_bad_field_without_partial_commit(self):
        self.source.write_text(SAMPLE + SAMPLE.splitlines()[-1].replace("Cross Trade", "Guess") + "\n")
        cmd = [sys.executable, "-m", "futures_lab.profit_trade_parquet",
               str(self.source), str(self.output), "--symbol", SYMBOL,
               "--session-date", DAY, "--expected-sha256", sha256(self.source), "--synthetic"]
        completed = subprocess.run(cmd, text=True, capture_output=True)
        self.assertEqual(completed.returncode, 2, completed.stderr)
        self.assertIn("invalid field or label", completed.stderr)
        self.assertEqual(list(self.output.iterdir()), [])
        self.source.write_text(SAMPLE)
        cmd[-2] = sha256(self.source)
        completed = subprocess.run(cmd, text=True, capture_output=True)
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertEqual(json.loads(completed.stdout)["rows"], 6)

if __name__ == "__main__":
    unittest.main()
