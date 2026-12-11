import unittest
from datetime import datetime,timedelta,timezone
from fractions import Fraction as F
from futures_lab.research_confluence import confluence
from futures_lab.research_flow_regime import FlowPolicy
from futures_lab.tradingview_alert import parse_alert

class ConfluenceTests(unittest.TestCase):
    def run_case(self,**changes):
        t=datetime(2026,11,30,13,0,5,tzinfo=timezone.utc)
        alert=parse_alert(dict(symbol="WINZ26",bar_close="2026-11-30T13:00:00Z",
            direction=1,interval_minutes=5,confirmed=True),received_at=t,max_age=timedelta(seconds=30))
        args=dict(inputs=(F(1,2),F(1),1,F(1,2),0,0,10),symbol="WINZ26",
            decision_at=t,flow_at=t,alert=alert,model_direction=1,
            policy=FlowPolicy(F(4,5),F(1,5),F(1,5),2),
            max_flow_age=timedelta(seconds=2),max_alert_age=timedelta(seconds=30))
        args.update(changes)
        return confluence(**args)
    def test_agreement(self):
        r=self.run_case()
        self.assertEqual(r["direction"],1)
        self.assertFalse(r["live_approved"])
        self.assertFalse(r["source_authenticated"])
    def test_disagreement(self):
        for changes,reason in ((dict(model_direction=-1),"model_disagreement"),
                               (dict(alert=None),"missing_alert"),
                               (dict(symbol="WDOZ26"),"contract_mismatch"),
                               (dict(inputs=(F(1,2),F(1),3,F(1,2),0,0,10)),"wide_spread")):
            with self.subTest(reason=reason):
                r=self.run_case(**changes)
                self.assertIsNone(r["direction"])
                self.assertEqual(r["reason"],reason)
    def test_future_flow(self):
        r=self.run_case(flow_at=datetime(2026,11,30,13,0,6,tzinfo=timezone.utc))
        self.assertIsNone(r["direction"])
        self.assertEqual(r["reason"],"invalid_flow_time")
