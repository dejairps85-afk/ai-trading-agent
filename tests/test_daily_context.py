import unittest
from futures_lab.daily_context import DailyContext

class DailyContextTests(unittest.TestCase):
    def test_strict_prior_and_contract_isolation(self):
        rows = [
            dict(date="2026-10-02", symbol="WDOZ26", close=100, high=110, low=90, settlement=105, previous_settlement=100),
            dict(date="2026-10-05", symbol="WDOZ26", close=999),
            dict(date="2026-10-02", symbol="WINZ26", close=500),
        ]
        context = DailyContext(rows)
        self.assertIsNone(context.before("WDOZ26", "2026-10-02"))
        self.assertIsNone(context.before("WDOX26", "2026-10-05"))
        result = context.before("WDOZ26", "2026-10-05")
        self.assertEqual(result["source_date"], "2026-10-02")
        self.assertEqual(result["age_days"], 3)
        self.assertAlmostEqual(result["range_ratio"], .2)
        self.assertAlmostEqual(result["settlement_return"], .05)
        self.assertFalse(result["publication_verified"])
        self.assertNotIn("range_ratio", context.before("WINZ26", "2026-10-05"))

    def test_conflict_and_invalid_fields(self):
        row = dict(date="2026-10-02", symbol="WDOZ26", close="NaN", high=110, low=90, trade_count=-1)
        context = DailyContext([row, row])
        result = context.before("WDOZ26", "2026-10-05")
        self.assertNotIn("range_ratio", result)
        self.assertNotIn("trade_count", result)
        with self.assertRaises(ValueError):
            DailyContext([row, dict(row, close=100)])

if __name__ == "__main__":
    unittest.main()
