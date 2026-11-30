import unittest
from decimal import Decimal as D
from fractions import Fraction as F
from futures_lab.research_market_state import StatePolicy
from futures_lab.research_q_replay import ReplayRow,replay

class ReplayTests(unittest.TestCase):
    def test_frozen(self):
        def row(t,price):
            s=dict(symbol="WINZ26",as_of_ns=t,last_trade_ns=t,
                profile=dict(delta=6,total_volume=10,aggression_coverage=F(1),vwap_ticks=F(100)),
                absorption=None)
            return ReplayRow(s,100,(price,),t+1)
        r=replay([row(1,110),row(3,110),row(10,90),row(12,90)],
            symbol="WINZ26",split_ns=10,cutoff_ns=20,
            policy=StatePolicy(F(4,5),F(1,2),2,5),tick_value=D(1),
            round_trip_cost=D(1),risk_penalty=D(0))
        self.assertEqual(r["train_count"],2)
        self.assertEqual(r["test_count"],2)
        self.assertEqual(r["net"],D(-22))
        self.assertEqual(r["flat_baseline"],D(0))
        self.assertFalse(r["live_approved"])
