import unittest,json
from decimal import Decimal as D
from fractions import Fraction as F
from futures_lab.research_decision_pipeline import explain_decision
from futures_lab.research_expert_router import ExpertEvidence
from futures_lab.research_q_agent import QAgent
from futures_lab.research_flow_regime import FlowPolicy
from futures_lab.research_ensemble import Decision

class PipelineTests(unittest.TestCase):
    def test_trace(self):
        state=(1,1)
        agent=QAgent()
        agent.update(state,1,D(10),state,terminal=True)
        evidence=[ExpertEvidence("trend","WINZ26",state,8,10,D(20),D(2))]
        args=dict(symbol="WINZ26",state=state,as_of_ns=10,observed_ns=9,
            max_age_ns=2,min_trades=5,max_drawdown=D(10),
            flow_policy=FlowPolicy(F(4,5),F(1,4),F(1,4),2),
            model_decision=Decision(1,F(3,4),(1,1,1,-1)),min_agreement=F(3,4),
            risk_halted=False,review_required=False)
        def run(**change):
            return explain_decision(evidence,{"trend":agent},(F(1,2),F(1),1,F(1,2),0,0,0),**dict(args,**change))
        r=run()
        self.assertEqual(json.loads(json.dumps(r))["direction"],1)
        self.assertEqual(r["expert"],"trend")
        self.assertFalse(r["live_approved"])
        r=run(risk_halted=True)
        self.assertIsNone(r["direction"])
        self.assertIn("risk_halted",r["reasons"])
