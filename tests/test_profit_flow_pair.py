import json
import random
import tempfile
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path

from futures_lab.profit_flow_pair import _align, analyze_synthetic_pair
from futures_lab.profit_trade_parquet import SIDES, WIDTHS, convert, sha256

DAY = date(2026, 12, 10)
START = datetime(2026, 12, 10, 9)
FULL, MINI = "INDZ26", "WINZ26"


def row(second, quantity, label, symbol=FULL):
    return dict(symbol=symbol, session_date=DAY, timestamp_local=START + timedelta(seconds=second),
                quantity=quantity, label=label)


class TestProfitFlowPair(unittest.TestCase):
    def setUp(self):
        self.full = [row(1, 50, "Buyer"), row(1, 100, "Buyer"), row(1, 49, "Seller"),
                     row(5, 51, "Buyer"), row(10, 100, "Auction"),
                     row(15, 100, "Seller"), row(25, 150, "Seller")]
        self.mini = [row(3, 249, "Buyer", MINI), row(3, 250, "Seller", MINI),
                     row(20, 999, "Cross Trade", MINI), row(25, 250, "RLP", MINI)]

    def align(self, full=None, mini=None, width=5, symbols=(FULL, MINI)):
        return _align(self.full if full is None else full, self.mini if mini is None else mini,
                      full=symbols[0], mini=symbols[1], day=DAY, seconds=width)

    def test_boundaries_missing_and_thresholds(self):
        a, b, c, d, e, f = self.align()
        self.assertEqual(a["full"]["delta"], 101)
        self.assertEqual(a["full"]["large_count"]["50"], dict(zip(SIDES, (2, 0, 0, 0, 0))))
        self.assertEqual(a["full"]["large_count"]["100"]["Buyer"], 1)
        self.assertEqual(a["mini"]["large_count"]["250"]["Seller"], 1)
        self.assertEqual(a["mini"]["large_count"]["250"]["Buyer"], 0)
        self.assertTrue(a["direction_conflict"])
        self.assertGreater(a["imbalance_difference"], 0)
        self.assertEqual(a["available_from_local"], START + timedelta(seconds=5))
        self.assertEqual(b["full"]["persistence"], 2)
        self.assertIsNone(b["mini"])
        self.assertIsNone(b["imbalance_difference"])
        self.assertIsNone(c["full"]["imbalance"])
        self.assertEqual(c["full"]["large_count"]["100"]["Auction"], 1)
        self.assertEqual(d["full"]["persistence"], -1)
        self.assertIsNone(e["full"])
        self.assertEqual(e["mini"]["volume"]["Cross Trade"], 999)
        self.assertEqual(f["mini"]["volume"]["RLP"], 250)
        self.assertEqual(f["full"]["persistence"], -1)
        self.assertIsNone(f["direction_conflict"])

    def test_permutations_conservation_and_no_future(self):
        for width in WIDTHS:
            rng = random.Random(1)
            shuffled_f, shuffled_m = self.full[:], self.mini[:]
            rng.shuffle(shuffled_f)
            rng.shuffle(shuffled_m)
            original = self.align(width=width)
            self.assertEqual(self.align(shuffled_f, shuffled_m, width), original)
            self.assertEqual(sum(sum(x["full"]["volume"].values()) for x in original if x["full"]),
                             sum(x["quantity"] for x in self.full))
            cutoff = START + timedelta(seconds=width)
            partial = self.align([x for x in self.full if x["timestamp_local"] < cutoff],
                                 [x for x in self.mini if x["timestamp_local"] < cutoff], width)
            self.assertEqual(partial, [x for x in original if x["available_from_local"] <= cutoff])

    def test_same_expiry_dollar_and_wrong_session(self):
        full = [dict(self.full[0], symbol="DOLF27")]
        mini = [dict(self.mini[0], symbol="WDOF27")]
        self.assertEqual(len(self.align(full, mini, symbols=("DOLF27", "WDOF27"))), 1)
        with self.assertRaises(ValueError):
            self.align(symbols=("DOLF27", "WDOZ26"))
        with self.assertRaises(ValueError):
            self.align([dict(self.full[0], session_date=DAY + timedelta(days=1))])

    def test_converter_integration_and_rejections(self):
        try:
            import pyarrow  # noqa: F401
        except ImportError:
            self.skipTest("PyArrow unavailable")
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            for symbol, source in ((FULL, self.full), (MINI, self.mini)):
                raw = root / (symbol + ".csv")
                lines = []
                for x in sorted(source, key=lambda item: item["timestamp_local"], reverse=True):
                    t = x["timestamp_local"].strftime("%H:%M:%S")
                    lines.append(f"{symbol};12/10/2026;{t};1;100.25;{x['quantity']};2;{x['label']}")
                raw.write_text("\n".join(lines) + "\n", encoding="ascii")
                convert(raw, root, symbol=symbol, session_date=DAY.isoformat(),
                        expected_sha256=sha256(raw), synthetic=True)
            full, mini = (root / (sym + "_" + DAY.isoformat()) for sym in (FULL, MINI))
            result = analyze_synthetic_pair(full, mini, seconds=5)
            self.assertEqual(result["rows"], self.align())
            self.assertFalse(result["training_approved"])
            trade = full / "trades.parquet"
            trade.write_bytes(trade.read_bytes() + b"alt")
            with self.assertRaisesRegex(ValueError, "hash mismatch"):
                analyze_synthetic_pair(full, mini, seconds=5)
            manifest = mini / "manifest.json"
            state = json.loads(manifest.read_text(encoding="utf-8"))
            state["synthetic"] = False
            manifest.write_text(json.dumps(state), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "only synthetic"):
                analyze_synthetic_pair(full, mini, seconds=5)
