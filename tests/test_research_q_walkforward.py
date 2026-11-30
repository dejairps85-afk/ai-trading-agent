import unittest
from decimal import Decimal as D
from fractions import Fraction as F
from futures_lab.research_q_replay import ReplayRow
from futures_lab.research_market_state import StatePolicy
from futures_lab.research_q_walkforward import walkforward

class WalkforwardTests(unittest.TestCase):
    def test_costs(self):
        rows=[]
        for t in (1,3,10,12,20,22):
            s=dict(symbol="WINZ26",as_of_ns=t,last_trade_ns=t,
                profile=dict(delta=6,total_volume=10,aggression_coverage=F(1),vwap_ticks=F(100)),absorption=None)
            rows.append(ReplayRow(s,100,(110,),t+1))
        args=dict(symbol="WINZ26",policy=StatePolicy(F(4,5),F(1,2),2,5),
                  tick_value=D(1),risk_penalty=D(0),costs=(D(1),D(3)))
        r=walkforward(rows,windows=((10,20),(20,30)),**args)
        self.assertEqual([s["net"] for s in r["scenarios"]],[D(36),D(28)])
        self.assertTrue(all(s["complete"] for s in r["scenarios"]))
        self.assertFalse(r["live_approved"])
        with self.assertRaises(ValueError):
            walkforward(rows,windows=((10,21),(20,30)),**args)
