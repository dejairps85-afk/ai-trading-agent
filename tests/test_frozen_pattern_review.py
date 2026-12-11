import unittest
from futures_lab.frozen_pattern_review import audit,specification_id

class FrozenPatternReviewTests(unittest.TestCase):
    def spec(self):
        return dict(symbol="WINZ26",observation_ms=100,horizon_ms=500,latency_ms=10,flow_min=50,large_level=250,patterns=[["stalled_flow",1,"ask"]],discovery_dates=["2026-10-14"])
    def test_empty_validation_abstains(self):
        s=self.spec()
        r=audit(s,[],frozen_id=specification_id(s))
        self.assertEqual(r["observe_only"],1)
        self.assertFalse(r["order_permission"])
    def test_modified_settings_rejected(self):
        s=self.spec();d=specification_id(s);s["horizon_ms"]=1000
        with self.assertRaises(ValueError):audit(s,[],frozen_id=d)
    def test_duplicate_hypotheses(self):
        s=self.spec();s["patterns"]*=2
        with self.assertRaises(ValueError):specification_id(s)
    def test_mismatched_contract(self):
        s=self.spec();d=specification_id(s)
        with self.assertRaises(ValueError):audit(s,[dict(symbol="WINJ25",specification_id=d,date="2026-11-01")],frozen_id=d)
    def test_earlier_session_rejected(self):
        s=self.spec();d=specification_id(s)
        with self.assertRaises(ValueError):audit(s,[dict(symbol=s["symbol"],specification_id=d,date="2026-10-13")],frozen_id=d)
    def test_wdo_not_silently_priced_as_win(self):
        s=self.spec();s["symbol"]="WDOZ26"
        with self.assertRaises(ValueError):specification_id(s)
