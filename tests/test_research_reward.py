import unittest
from decimal import Decimal as D
from futures_lab.research_reward import trade_reward

class RewardTests(unittest.TestCase):
    def test_reward(self):
        for action,move in ((1,10),(-1,-10),(0,10)):
            r=trade_reward(action=action,move_ticks=move,tick_value=D(1),quantity=2,
                round_trip_cost=D(2),adverse_ticks=3,risk_penalty=D("0.5"))
            self.assertEqual(r["reward"],D(13) if action else D(0))
            self.assertFalse(r["live_approved"])
    def test_invalid(self):
        with self.assertRaises(ValueError):
            trade_reward(action=True,move_ticks=1,tick_value=D(1),quantity=1,
                round_trip_cost=D(0),adverse_ticks=0,risk_penalty=D(0))
