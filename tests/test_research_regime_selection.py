import unittest
from fractions import Fraction as F
from types import SimpleNamespace as S
from futures_lab.research_flow_regime import FlowPolicy
from futures_lab.research_regime_selection import select_regime_models

class RegimeSelectionTests(unittest.TestCase):
    def sample(self,t,side):
        return S(symbol="WINZ26",start_ns=t,end_ns=t+1,label_end_ns=t+2,
                 inputs=(F(side,2),F(1),1,F(side,2),F(0),F(0),10),target=side)
    def run_case(self,train,validation,min_signals=1):
        def fit(rows):
            self.assertTrue(all(len(s.inputs)==8 for s in rows))
            return S(predict=lambda x: 1 if x[0]>0 else -1)
        return select_regime_models(train,validation,fitters={"a":fit,"b":fit},
            policy=FlowPolicy(F(4,5),F(1,5),F(1,5),2),
            min_signals=min_signals,min_precision=F(3,4))
    def test_selection(self):
        r=self.run_case([self.sample(0,1)],[self.sample(3,1),self.sample(6,-1)])
        self.assertEqual(dict(r.winners),{"buy_pressure":"a","sell_pressure":"a"})
        self.assertFalse(r.live_approved)
        self.assertEqual(r.validation_end_ns,8)
    def test_abstain(self):
        r=self.run_case([self.sample(0,1)],[self.sample(3,1)],2)
        self.assertTrue(all(v is None for v in r.winners.values()))
    def test_overlap(self):
        with self.assertRaises(ValueError):
            self.run_case([self.sample(0,1)],[self.sample(1,1)])
