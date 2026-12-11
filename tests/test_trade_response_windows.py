import unittest
from datetime import datetime,timezone,timedelta
from futures_lab.trade_response_windows import TradeResponseStudy

class TradeResponseStudyTests(unittest.TestCase):
    def run_case(self,events):
        s=TradeResponseStudy(observation_ms=100,latency_ms=10,horizon_ms=100,flow_min=50)
        t=datetime(2026,12,3,tzinfo=timezone.utc)
        for ms,p,q,side in events:s.add(t+timedelta(milliseconds=ms),p,q,side)
        return s.finish()
    def test_gap_not_used_in_signal_or_outcome(self):
        r=self.run_case([(0,100,50,"buy"),(90,100,1,"buy"),(100,200,900,"sell"),(110,101,1,"sell"),(200,103,1,"buy"),(210,104,1,"buy")])
        self.assertEqual(r["completed_windows"],1)
        self.assertEqual(r["patterns"][0]["pattern"],"stalled_flow")
        self.assertEqual(r["patterns"][0]["frequencies"]["up"],1)
        self.assertTrue(r["terminal_cycle_excluded"])
        self.assertFalse(r["executable_pnl"])
    def test_missing_outcome_not_flat(self):
        r=self.run_case([(0,100,50,"buy"),(420,100,50,"buy")])
        self.assertEqual(r["completed_windows"],0)
        self.assertEqual(r["empty_or_incomplete_windows"],1)
        self.assertEqual(r["fully_empty_cycles"],1)
    def test_unknown_aggression(self):
        r=self.run_case([(0,100,50,"buy"),(90,100,1,"unknown"),(110,100,1,"buy"),(200,100,1,"sell"),(210,100,1,"buy")])
        self.assertEqual(r["patterns"][0]["pattern"],"weak_flow")
        self.assertEqual(r["patterns"][0]["frequencies"]["flat"],1)
    def test_unfinished_cycle_never_used(self):
        r=self.run_case([(0,100,50,"buy"),(110,100,1,"sell"),(200,103,1,"buy")])
        self.assertEqual(r["completed_windows"],0)
    def test_single_future_trade_not_flat(self):
        r=self.run_case([(0,100,50,"buy"),(90,100,1,"buy"),(110,101,1,"sell"),(210,104,1,"buy")])
        self.assertEqual(r["completed_windows"],0)
        self.assertEqual(r["insufficient_distinct_timestamps"],1)
    def test_same_timestamp_trades_not_two_price_observations(self):
        r=self.run_case([(0,100,50,"buy"),(90,100,1,"buy"),(110,101,1,"sell"),(110,102,1,"buy"),(210,104,1,"buy")])
        self.assertEqual(r["completed_windows"],0)
        self.assertEqual(r["insufficient_distinct_timestamps"],1)
