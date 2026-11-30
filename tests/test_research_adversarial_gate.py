import unittest
from fractions import Fraction as F
from futures_lab.research_adversarial_gate import critique
from futures_lab.research_flow_regime import FlowPolicy
from futures_lab.research_ensemble import Decision

class CritiqueTests(unittest.TestCase):
    def test_veto(self):
        args=dict(flow_policy=FlowPolicy(F(4,5),F(1,4),F(1,4),2),
            model_decision=Decision(1,F(3,4),(1,1,1,-1)),min_agreement=F(3,4),
            as_of_ns=10,observed_ns=9,max_age_ns=2,risk_halted=False,review_required=False)
        p=dict(direction=1,expert="trend",mode="PAPER_ONLY")
        inputs=(F(1,2),F(1),1,F(1,2),0,0,0)
        self.assertTrue(critique(p,inputs,**args)["paper_candidate"])
        for change in (dict(risk_halted=True),dict(review_required=True),dict(observed_ns=11),
                       dict(model_decision=Decision(-1,F(1),(-1,)*4))):
            r=critique(p,inputs,**dict(args,**change))
            self.assertIsNone(r["direction"])
            self.assertFalse(r["live_approved"])
        self.assertIsNone(critique(p,(-F(1,2),*inputs[1:]),**args)["direction"])
