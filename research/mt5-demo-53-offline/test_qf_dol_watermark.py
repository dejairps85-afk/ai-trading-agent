import unittest
from qf_dol_watermark import Tick, CoverageProof, evaluate

CUT, DEC = 1_000_000, 1_001_000
def proof(until=CUT, recv=DEC-100, documented=True):
    return CoverageProof("DOL", until, recv, "fixture", documented)

class WatermarkTest(unittest.TestCase):
    def test_proven_no_trade_interval_ready(self):
        d = evaluate("DOL", CUT, DEC, [], proof())
        self.assertTrue(d.ready); self.assertIsNone(d.last_trade_msc)
        self.assertEqual(d.coverage_watermark_msc, CUT)
    def test_empty_query_without_proof_not_ready(self):
        d = evaluate("DOL", CUT, DEC, [], None)
        self.assertFalse(d.ready); self.assertEqual(d.reason, "no_coverage_proof")
    def test_gap_before_cutoff_not_ready(self):
        d = evaluate("DOL", CUT, DEC, [], proof(until=CUT-1))
        self.assertFalse(d.ready); self.assertEqual(d.reason, "coverage_gap_before_cutoff")
    def test_undocumented_quote_heartbeat_not_proof(self):
        q = Tick("DOL", CUT+5000, DEC-50, is_trade=False)
        d = evaluate("DOL", CUT, DEC, [q], proof(documented=False))
        self.assertFalse(d.ready); self.assertEqual(d.feature_ticks, [])
    def test_quote_ticks_never_enter_features(self):
        q = Tick("DOL", CUT-10, DEC-50, is_trade=False)
        tr = Tick("DOL", CUT-20, DEC-50, is_trade=True, seq=1)
        d = evaluate("DOL", CUT, DEC, [q, tr], proof())
        self.assertTrue(d.ready); self.assertEqual(d.feature_ticks, [tr])
        self.assertEqual(d.last_trade_msc, CUT-20)
    def test_late_tick_in_window_refused(self):
        tr = Tick("DOL", CUT-10, DEC+1, is_trade=True, seq=1)
        d = evaluate("DOL", CUT, DEC, [tr], proof())
        self.assertFalse(d.ready); self.assertEqual(d.reason, "late_tick_in_window")
    def test_future_trade_excluded_causal_cutoff(self):
        tr = Tick("DOL", CUT+1, DEC-50, is_trade=True, seq=1)
        d = evaluate("DOL", CUT, DEC, [tr], proof())
        self.assertTrue(d.ready); self.assertEqual(d.feature_ticks, [])
    def test_duplicates_preserved_and_counted(self):
        a = Tick("DOL", CUT-10, DEC-50, True, flags=1, seq=7)
        d = evaluate("DOL", CUT, DEC, [a, a], proof())
        self.assertTrue(d.ready); self.assertEqual(len(d.feature_ticks), 2)
        self.assertEqual(d.duplicate_count, 1)
    def test_proof_after_decision_refused(self):
        d = evaluate("DOL", CUT, DEC, [], proof(recv=DEC+1))
        self.assertFalse(d.ready)
    def test_last_trade_lagging_is_not_gap_when_proven(self):
        # Galego sample shape: last DOL trade seconds before cutoff, but a
        # documented coverage proof would make the no-trade tail legitimate.
        tr = Tick("DOL", CUT-5907, DEC-400, True, seq=1)
        d = evaluate("DOL", CUT, DEC, [tr], proof())
        self.assertTrue(d.ready); self.assertEqual(d.last_trade_msc, CUT-5907)

if __name__ == "__main__":
    unittest.main()
