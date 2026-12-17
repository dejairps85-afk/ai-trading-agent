from datetime import datetime
import unittest

from qf_mini_replay_audit import audit, FIELDS
from qf_mt5_calibration_shadow import _fixture_model

BASE = int(datetime.fromisoformat("2026-12-17T12:15:00+00:00").timestamp())


def poll(symbol, arrival, ticks, *, flags=56):
    return {"symbol": symbol, "received_utc": BASE + arrival, "fields": list(FIELDS),
            "raw_from": BASE, "raw_to": BASE + 60,
            "ticks": [(BASE + sec, (BASE + sec) * 1000, 5700.0, 5700.5,
                       5700.0, 2, 2.0, flags) for sec in ticks]}


class MiniReplayTest(unittest.TestCase):
    def run_audit(self, polls, pin=None):
        model = _fixture_model("qf008-rf-classifier-v1", "mini_original")
        return audit(polls, model=model, pin=pin or model["manifest_sha256"],
                     symbol="WDOF27", session="2026-12-17", shift=0, allow_fixture=True)

    def test_no_dol_needed_and_no_future_price(self):
        out = self.run_audit([poll("WDOF27", 9, [5]), poll("DOLF27", 10, [10]),
                              poll("WDOF27", 10.25, [5, 10, 11])])
        self.assertEqual(out["counts"]["closed_bins"], 1)
        self.assertEqual(out["counts"]["input_received_by_target"], 1)
        self.assertEqual(out["counts"]["future_stamp_rows"], 1)
        self.assertEqual(out["max_input_delay_seconds"], -0.75)
        self.assertEqual(out["orders_sent"], 0)

    def test_stops_if_quote_only_advances(self):
        out = self.run_audit([poll("WDOF27", 6, [5]),
                              poll("WDOF27", 10.5, [10], flags=6)])
        self.assertNotIn("closed_bins", out["counts"])

    def test_overlap_and_late_extra_identical_trade(self):
        out = self.run_audit([poll("WDOF27", 10.5, [5, 10]),
                              poll("WDOF27", 11, [5, 10]),
                              poll("WDOF27", 12, [5, 5, 10])])
        self.assertEqual(out["counts"]["late_arrivals_after_freeze"], 1)
        self.assertEqual(out["counts"]["candidates"], 1)

    def test_late_input_never_counted_on_time(self):
        out = self.run_audit([poll("WDOF27", 14, [5, 10])])
        self.assertEqual(out["counts"]["input_received_by_target"], 0)

    def test_invalid_pin_and_clock_fail_closed(self):
        with self.assertRaisesRegex(ValueError, "pin_externo"):
            self.run_audit([], pin="wrong")
        with self.assertRaisesRegex(ValueError, "nonmonotonic"):
            self.run_audit([poll("WDOF27", 7, [5]), poll("WDOF27", 6, [5])])


if __name__ == "__main__":
    unittest.main()
