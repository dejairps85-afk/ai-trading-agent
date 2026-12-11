import unittest
from fractions import Fraction as F
from types import SimpleNamespace
from futures_lab.research_flow_regime import FlowPolicy,classify_flow,guarded_decision

class FlowRegimeTests(unittest.TestCase):
    policy=FlowPolicy(F(4,5),F(1,5),F(1,5),2)
    def inputs(self,delta=F(1,2),imbalance=F(1,2),coverage=F(1),spread=1):
        return (delta,coverage,spread,imbalance,F(0),F(0),10)
    def classify(self,**kw):
        return classify_flow(self.inputs(**kw),policy=self.policy)
    def test_pressure(self):
        self.assertEqual(self.classify(),"buy_pressure")
        self.assertEqual(self.classify(delta=F(-1,2),imbalance=F(-1,2)),"sell_pressure")
    def test_conflict(self):
        self.assertEqual(self.classify(imbalance=F(-1,2)),"conflicting_flow")
    def test_weak(self):
        self.assertEqual(self.classify(delta=F(0)),"weak_flow")
    def test_quality(self):
        self.assertEqual(self.classify(coverage=F(1,2)),"low_coverage")
        self.assertEqual(self.classify(spread=3),"wide_spread")
        self.assertEqual(classify_flow((None,)*7,policy=self.policy),"missing_data")
    def test_invalid(self):
        with self.assertRaises(ValueError):
            self.classify(delta=F(2))
    def test_guard(self):
        for vote,expected in [(1,1),(-1,None),(0,None),(None,None)]:
            model=SimpleNamespace(decide=lambda *a,**k:SimpleNamespace(direction=vote))
            r=guarded_decision(model,self.inputs(),policy=self.policy,min_agreement=F(3,4))
            self.assertEqual(r["direction"],expected)
            self.assertFalse(r["live_approved"])
    def test_bad_market_skips_model(self):
        r=guarded_decision(None,self.inputs(spread=3),policy=self.policy,min_agreement=F(3,4))
        self.assertIsNone(r["direction"])
