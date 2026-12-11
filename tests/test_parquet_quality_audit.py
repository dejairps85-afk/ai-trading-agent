import unittest
from scripts.audit_existing_parquet import QualityAudit


class TestQualityAudit(unittest.TestCase):
    def test_raw_observations(self):
        a = QualityAudit()
        a.observe(("WIN", 1, "a", 10, 20, 30, 40, 100, 1))
        a.observe(("WDO", 2, "a", 1, 2, 3, 4, 100, 1))
        a.observe(("WIN", 1, "a", 9, 19, 30, 39, float("nan"), 0))
        c = a.counts["WIN"]
        for name in ("repeated_trade_id", "timestamp_regressions",
                     "entry_time_regressions", "sequence_ties",
                     "rpt_seq_regressions", "invalid_price", "invalid_quantity"):
            self.assertEqual(c[name], 1, name)
        self.assertEqual(a.counts["WDO"]["repeated_trade_id"], 0)
