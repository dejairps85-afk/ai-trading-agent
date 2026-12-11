import unittest
from futures_lab.selective_pattern_gate import review

class SelectivePatternGateTests(unittest.TestCase):
    def pattern(self):
        return dict(pattern=["stalled_flow",1,"ask"],n=150,independent_sessions_verified=True,buy_stress_positive=110,buy_stress_win_lower_session_aware=.61,buy_stress_mean_brl=2,sell_stress_positive=20,sell_stress_win_lower_session_aware=.1,sell_stress_mean_brl=-4)
    def test_same_capture_rejected(self):
        r=review(self.pattern())
        self.assertTrue(r["observe_only"])
        self.assertFalse(r["order_permission"])
    def test_qualified_research_only(self):
        r=review(self.pattern(),independent_sessions=12,independent_validation=True)
        self.assertTrue(r["sides"]["buy"]["eligible_for_research_review"])
        self.assertFalse(r["order_permission"])
        self.assertFalse(r["training_approved"])
    def test_small_sample_rejected(self):
        p=self.pattern();p["n"]=20
        self.assertTrue(review(p,independent_sessions=12,independent_validation=True)["observe_only"])
    def test_missing_session_adjusted_confidence(self):
        p=self.pattern();del p["buy_stress_win_lower_session_aware"]
        self.assertTrue(review(p,independent_sessions=12,independent_validation=True)["observe_only"])
    def test_cost_filter(self):
        p=self.pattern();p["buy_stress_mean_brl"]=.5
        self.assertTrue(review(p,independent_sessions=12,independent_validation=True)["observe_only"])
