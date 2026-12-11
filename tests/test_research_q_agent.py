import unittest
from decimal import Decimal as D
from fractions import Fraction as F
from futures_lab.research_q_agent import QAgent

class QTests(unittest.TestCase):
    def test_learning(self):
        a=QAgent(alpha=F(1,2),gamma=F(1,2))
        self.assertEqual(a.decide((1,)),0)
        a.update((2,),1,D(10),(3,),terminal=True)
        r=a.update((1,),-1,D(2),(2,))
        self.assertEqual(r["value"],F(9,4))
        self.assertEqual(a.decide((1,)),-1)
        a.update((1,),-1,D(-10),(2,),terminal=True)
        self.assertEqual(a.decide((1,)),0)
        self.assertFalse(r["live_approved"])
    def test_capacity(self):
        a=QAgent(max_states=1)
        a.update((1,),0,D(0),(2,))
        with self.assertRaises(ValueError):
            a.update((2,),0,D(0),(3,))
