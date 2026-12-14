import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/qf019_replay_compare.py"
HEAD = "side,quantity,entry_at,exit_at,entry_price,exit_price,signal_at,exit_reason\n"
D = "2026-01-05T"


def row(side="BUY", entry="09:16:00", exit_="09:17:00", a=100, b=110, qty=1, signal=""):
    return f"{side},{qty},{D}{entry},{D}{exit_},{a},{b},{D + signal if signal else ''},TIME\n"


def invoke(ref, run):
    with TemporaryDirectory() as wd:
        a, b = Path(wd) / "ref.csv", Path(wd) / "run.csv"
        a.write_text(HEAD + ref, encoding="utf-8")
        b.write_text(HEAD + run, encoding="utf-8")
        return subprocess.run([sys.executable, str(SCRIPT), str(a), str(b), "--session", "2026-01-05"],
                              text=True, capture_output=True, check=False)


class ReplayCompare(unittest.TestCase):
    def test_pairs_and_attribution_long_short(self):
        ref = row(signal="09:15:00") + row("SELL", "10:16:00", "10:17:00", 105, 100)
        run = row(entry="09:16:01", a=105, b=105, signal="09:15:00") + row(
            "SELL", "10:16:01", "10:17:01", 105, 105)
        out = invoke(ref, run)
        self.assertEqual(out.returncode, 0, out.stderr)
        report = json.loads(out.stdout)
        self.assertEqual(report["matched_trades"], 2)
        self.assertEqual(report["matched_entry_price_delta_adverse_points"], "5")
        self.assertEqual(report["matched_exit_price_delta_adverse_points"], "10")
        self.assertEqual(report["replay_minus_reference_points"], "-15")
        self.assertEqual(report["signal_timestamp_pairs_compared"], 1)
        self.assertEqual(report["replay"]["gross_brl_from_prices"], "0.00")

    def test_adjacent_minutes_and_opposite_side_not_paired(self):
        out = invoke(row() + row("BUY", "10:16:00", "10:17:00"), row(
            "SELL") + row("BUY", "10:17:00", "10:18:00"))
        self.assertEqual(out.returncode, 0, out.stderr)
        report = json.loads(out.stdout)
        self.assertEqual(report["matched_trades"], 0)
        self.assertEqual(report["reference_only"]["trades"], 2)
        self.assertEqual(report["replay_only"]["trades"], 2)

    def test_rejects_duplicate_ambiguous_match(self):
        self.assertEqual(invoke(row() * 2, row()).returncode, 2)

    def test_rejects_overlapping_trips(self):
        self.assertEqual(invoke(row(exit_="09:20:00") + row(
            "SELL", "09:17:00", "09:18:00"), row()).returncode, 2)

    def test_bad_rows_fail_closed(self):
        for bad in (row(a=102), row(a="NaN"), row(qty=2), row(signal="09:17:00"),
                    row(entry="14:00:01", exit_="14:01:00"),
                    row().replace("2026-01-05", "2026-01-06"),
                    row(entry="09:16:00-03:00"), row().strip() + ",extra\n"):
            with self.subTest(bad=bad):
                self.assertEqual(invoke(row(), bad).returncode, 2)

    def test_empty_replay_is_not_false_positive(self):
        out = invoke(row(), "")
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(json.loads(out.stdout)["reference_only"]["trades"], 1)

    def test_late_exit_reported(self):
        out = invoke(row(), row(exit_="14:01:00"))
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(json.loads(out.stdout)["replay_exits_after_1400_minute"], 1)


if __name__ == "__main__":
    unittest.main()
