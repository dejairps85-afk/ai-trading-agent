import unittest
from datetime import date, timedelta
from decimal import Decimal

from futures_lab.replay_fill_audit import SyntheticFill
from futures_lab.replay_evidence_screen import screen_synthetic_evidence


class ReplayEvidenceScreenTests(unittest.TestCase):
    def days(self, n):
        return tuple(date(2026, 1, 5) + timedelta(days=i) for i in range(n))

    def ledger(self, points):
        return (SyntheticFill("a", 1, 100, "BUY", 1, Decimal(165000)),
                SyntheticFill("b", 2, 200, "SELL", 1, Decimal(165000 + points)))

    def screen(self, days, candidates, **kwargs):
        return screen_synthetic_evidence("WINZ26", days, candidates, synthetic=True, **kwargs)

    def test_all_positive_blocks_pass_arithmetic_only(self):
        days = self.days(60)
        r = self.screen(days, {"a": {d: self.ledger(50) for d in days}})
        a = r["candidates"]["a"]
        self.assertTrue(a["screen_pass"])
        self.assertEqual(a["positive_blocks"], 12)
        self.assertEqual(a["raw_p"], Decimal(1) / 4096)
        self.assertEqual(a["net_brl"], Decimal(300))
        self.assertFalse(r["promotion_approved"])
        self.assertFalse(r["independence_verified"])

    def test_two_days_cannot_pass(self):
        days = self.days(2)
        r = self.screen(days, {"a": {d: self.ledger(50) for d in days}})
        self.assertFalse(r["candidates"]["a"]["screen_pass"])
        self.assertIn("insufficient_complete_blocks", r["candidates"]["a"]["reasons"])

    def test_zero_sessions_do_not_create_evidence(self):
        days = self.days(60)
        a = self.screen(days, {"a": {d: () for d in days}})["candidates"]["a"]
        self.assertEqual(a["zero_blocks"], 12)
        self.assertEqual(a["raw_p"], 1)
        self.assertFalse(a["screen_pass"])

    def test_stress_blocks_nominal_profit(self):
        days = self.days(60)
        a = self.screen(days, {"a": {d: self.ledger(10) for d in days}})["candidates"]["a"]
        self.assertEqual(a["net_brl"], Decimal(-180))
        self.assertFalse(a["screen_pass"])

    def test_multiple_candidates_adjustment(self):
        days = self.days(60)
        ledger = {d: self.ledger(50) for d in days}
        r = self.screen(days, {"a": ledger, "b": ledger})
        self.assertEqual(r["candidates"]["a"]["adjusted_p"], Decimal(2) / 4096)

    def test_trailing_sessions_reported_and_included_in_pnl(self):
        days = self.days(61)
        ledger = {d: self.ledger(50) for d in days}
        ledger[days[-1]] = self.ledger(-2000)
        r = self.screen(days, {"a": ledger})
        self.assertEqual(r["trailing_sessions"], 1)
        self.assertEqual(r["candidates"]["a"]["positive_blocks"], 12)
        self.assertFalse(r["candidates"]["a"]["screen_pass"])

    def test_invalid_parameters_and_real_rejected(self):
        days = self.days(2)
        for kwargs in ({"block_size": 0}, {"min_blocks": 1}, {"primary_ticks": True},
                       {"alpha": Decimal("NaN")}, {"alpha": Decimal(1)}):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                self.screen(days, {"a": {d: () for d in days}}, **kwargs)
        with self.assertRaises(ValueError):
            screen_synthetic_evidence("WINZ26", days, {}, synthetic=False)


if __name__ == "__main__":
    unittest.main()
