import unittest
from decimal import Decimal as D
from fractions import Fraction as F
from futures_lab.research_orchestrator import ResearchOrchestrator
from futures_lab.research_experience_store import ExperienceStore
from futures_lab.research_flow_regime import FlowPolicy

class OrchestratorTests(unittest.TestCase):
    def test_abstention(self):
        store=ExperienceStore(":memory:")
        self.addCleanup(store.close)
        brain=ResearchOrchestrator(store,model_id="v1")
        r=brain.observe([],{},(F(0),F(1),1,F(0),0,0,0),
            symbol="WINZ26",state=(1,0),as_of_ns=10,observed_ns=9,max_age_ns=2,
            min_trades=5,max_drawdown=D(10),
            flow_policy=FlowPolicy(F(4,5),F(1,4),F(1,4),2),
            model_decision=None,min_agreement=F(3,4),risk_halted=False,review_required=False)
        key=r["experience_id"]
        self.assertFalse(r["paper_candidate"])
        with self.assertRaises(ValueError):
            brain.settle(experience_id=key,observed_ns=11,net=D(1))
        brain.settle(experience_id=key,observed_ns=11,net=D(0))
        self.assertEqual(store.resolved_before(11),())
        row=store.resolved_before(12)[0]
        self.assertEqual(row["direction"],0)
        self.assertIn("no_valid_expert_proposal",row["features"]["reasons"])
