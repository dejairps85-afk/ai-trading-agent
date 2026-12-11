import unittest
from decimal import Decimal as D
from futures_lab.research_expert_router import ExpertEvidence,route_expert
from futures_lab.research_q_agent import QAgent

class RouterTests(unittest.TestCase):
    def test_route(self):
        state=(1,1)
        a=QAgent()
        a.update(state,1,D(10),state,terminal=True)
        experts={"trend":a,"future":a,"risk":a}
        evidence=[ExpertEvidence(n,"WINZ26",state,t,10,D(net),D(dd))
                  for n,t,net,dd in (("trend",9,20,2),("future",10,100,1),("risk",9,200,30))]
        def route(rows):
            return route_expert(rows,experts,symbol="WINZ26",state=state,
                as_of_ns=10,min_trades=5,max_drawdown=D(10))
        r=route(evidence)
        self.assertEqual(r["expert"],"trend")
        self.assertEqual(r["direction"],1)
        self.assertFalse(r["live_approved"])
        self.assertIsNone(route(evidence[1:])["direction"])
