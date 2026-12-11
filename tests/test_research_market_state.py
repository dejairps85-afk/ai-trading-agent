import unittest
from fractions import Fraction as F
from futures_lab.research_market_state import market_state,StatePolicy

class StateTests(unittest.TestCase):
    def test_state(self):
        s=dict(symbol="WINZ26",as_of_ns=10,last_trade_ns=9,
            profile=dict(delta=6,total_volume=10,aggression_coverage=F(1),vwap_ticks=F(100)),
            absorption=dict(candidate="possible_sell_absorption"))
        policy=StatePolicy(F(4,5),F(1,2),2,5)
        self.assertEqual(market_state(s,last_price_ticks=102,policy=policy),(1,1,1,-1,1))
        s["last_trade_ns"]=1
        self.assertIsNone(market_state(s,last_price_ticks=102,policy=policy))
        s["last_trade_ns"]=9
        s["profile"]["aggression_coverage"]=F(1,2)
        self.assertIsNone(market_state(s,last_price_ticks=102,policy=policy))
