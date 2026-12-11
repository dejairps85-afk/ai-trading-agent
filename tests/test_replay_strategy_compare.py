import unittest
from datetime import date
from decimal import Decimal

from futures_lab.replay_fill_audit import SyntheticFill
from futures_lab.replay_strategy_compare import compare_synthetic_strategies


class ReplayStrategyCompareTests(unittest.TestCase):
    days = (date(2026, 12, 9), date(2026, 12, 10))

    def ledger(self, exit_price):
        return (SyntheticFill("a", 1, 100, "BUY", 1, Decimal("165000")),
                SyntheticFill("b", 2, 200, "SELL", 1, Decimal(exit_price)))

    def compare(self, strategies, **kwargs):
        return compare_synthetic_strategies("WINZ26", self.days, strategies,
                                           synthetic=True, **kwargs)

    def test_matched_dates_and_flat(self):
        a, b = self.days
        report = self.compare({"mini": {a: self.ledger("165050"), b: self.ledger("164975")},
                               "paired": {a: self.ledger("165025"), b: ()}})
        self.assertEqual(report["strategies"]["mini"]["scenarios"][0]["net_brl"], 3)
        self.assertEqual(report["strategies"]["paired"]["scenarios"][0]["net_brl"], 4)
        self.assertEqual(report["strategies"]["paired"]["active_sessions"], 1)
        self.assertEqual(report["strategies"]["paired"]["scenarios"][0]["mean_session_net_brl"], 2)
        self.assertEqual(report["strategies"]["flat"]["scenarios"][3]["net_brl"], 0)
        self.assertFalse(report["training_approved"])

    def test_stress_and_daily_drawdown(self):
        a, b = self.days
        r = self.compare({"mini": {a: self.ledger("165050"), b: self.ledger("164975")}})
        scenarios = r["strategies"]["mini"]["scenarios"]
        self.assertEqual([s["net_brl"] for s in scenarios], [3, -1, -5, -9])
        self.assertEqual([s["session_close_drawdown_brl"] for s in scenarios], [6, 8, 10, 12])
        self.assertEqual(scenarios[1]["negative_sessions"], 1)

    def test_missing_and_extra_dates_rejected(self):
        a, b = self.days
        for ledger in ({a: ()}, {a: (), b: (), date(2026, 12, 11): ()}):
            with self.subTest(ledger=ledger), self.assertRaises(ValueError):
                self.compare({"mini": ledger})

    def test_zero_trade_dates_retained(self):
        r = self.compare({"mini": {d: () for d in self.days}}, ticks_per_leg=(0, 2))
        mini = r["strategies"]["mini"]
        self.assertEqual(mini["active_sessions"], 0)
        self.assertEqual(mini["scenarios"][1]["flat_sessions"], 2)
        self.assertEqual(len(mini["scenarios"][1]["session_net_brl"]), 2)

    def test_invalid_dates(self):
        for days in ((), self.days[::-1], (self.days[0], self.days[0])):
            with self.subTest(days=days), self.assertRaises(ValueError):
                compare_synthetic_strategies("WINZ26", days, {"mini": {}}, synthetic=True)

    def test_reserved_name_and_real_rejected(self):
        with self.assertRaises(ValueError):
            self.compare({"flat": {d: () for d in self.days}})
        with self.assertRaises(ValueError):
            compare_synthetic_strategies("WINZ26", self.days, {}, synthetic=False)

    def test_unclosed_ledger_rejected(self):
        a, b = self.days
        with self.assertRaises(ValueError):
            self.compare({"mini": {a: self.ledger("165050")[:1], b: ()}})


if __name__ == "__main__":
    unittest.main()
