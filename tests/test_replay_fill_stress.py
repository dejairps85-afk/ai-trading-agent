import unittest
from datetime import date
from decimal import Decimal

from futures_lab.replay_fill_audit import SyntheticFill
from futures_lab.replay_fill_stress import stress_synthetic_fills


class ReplayFillStressTests(unittest.TestCase):
    def run_case(self, symbol, prices, sides=("BUY", "SELL"), qty=1, **kwargs):
        fills = tuple(SyntheticFill(str(i), i, 100*i, side, qty, Decimal(price))
                      for i, (side, price) in enumerate(zip(sides, prices), 1))
        return stress_synthetic_fills(symbol, date(2026, 12, 10), fills,
                                      synthetic=True, **kwargs)

    def test_win_net_cost_curve(self):
        r = self.run_case("WINZ26", ("165000", "165050"))
        self.assertEqual([s["net_brl"] for s in r["scenarios"]], [9, 7, 5, 3])
        self.assertEqual([s["additional_cost_brl"] for s in r["scenarios"]], [0, 2, 4, 6])

    def test_wdo_short_multiple_contracts(self):
        r = self.run_case("WDOF27", ("5400", "5399.5"), ("SELL", "BUY"), 2)
        self.assertEqual([s["net_brl"] for s in r["scenarios"]],
                         [Decimal(x) for x in ("5.20", "-14.80", "-34.80", "-54.80")])
        self.assertEqual(r["scenarios"][1]["losses"], 1)

    def test_realized_drawdown_changes(self):
        r = self.run_case("WINZ26", ("165000", "165050", "165000", "165025"),
                          ("BUY", "SELL", "SELL", "BUY"))
        self.assertEqual([s["realized_drawdown_brl"] for s in r["scenarios"]], [6, 8, 10, 12])

    def test_empty_ledger(self):
        r = self.run_case("WINZ26", (), ())
        self.assertEqual(r["round_trip_count"], 0)
        self.assertTrue(all(s["net_brl"] == 0 for s in r["scenarios"]))

    def test_invalid_scenario_grid(self):
        for ticks in ((), (1,), (0, -1), (0, 1, 1), (0, 2, 1), (0, True), (0, 1.5)):
            with self.subTest(ticks=ticks), self.assertRaises(ValueError):
                self.run_case("WINZ26", (), (), ticks_per_leg=ticks)

    def test_reject_real_or_unclosed(self):
        with self.assertRaises(ValueError):
            stress_synthetic_fills("WINZ26", date(2026, 12, 10), [], synthetic=False)
        with self.assertRaises(ValueError):
            self.run_case("WINZ26", ("165000",), ("BUY",))

    def test_original_fill_unchanged(self):
        fills = [SyntheticFill("a", 1, 100, "BUY", 1, Decimal("165000")),
                 SyntheticFill("b", 2, 200, "SELL", 1, Decimal("165005"))]
        before = tuple(fills)
        r = stress_synthetic_fills("WINZ26", date(2026, 12, 10), fills, synthetic=True)
        self.assertEqual(tuple(fills), before)
        self.assertEqual(r["scenarios"][0]["flat"], 1)
        self.assertEqual(r["scenarios"][1]["losses"], 1)


if __name__ == "__main__":
    unittest.main()
