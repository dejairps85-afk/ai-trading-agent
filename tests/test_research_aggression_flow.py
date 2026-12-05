import unittest
from fractions import Fraction
from futures_lab.research_aggression_flow import AggressionFlow

class AggressionTests(unittest.TestCase):
    def test_metrics(self):
        f=AggressionFlow(3)
        for i,s,q in [(1,'sell',20),(2,'unknown',10),(3,'buy',30),(4,'buy',10)]:
            f.append(i,s,q)
        m=f.metrics()
        self.assertEqual(m['delta'],40)
        self.assertEqual(m['coverage'],Fraction(4,5))
        self.assertEqual(m['streak'],2)
        self.assertEqual(m['normalized_delta'],1)
        f.append(5,'sell',20)
        self.assertEqual(f.metrics()['delta'],20)
        self.assertEqual(f.metrics()['streak'],1)

    def test_unknown_and_gap(self):
        f=AggressionFlow()
        f.append(1,'unknown',10)
        self.assertIsNone(f.metrics()['normalized_delta'])
        self.assertEqual(f.metrics()['coverage'],0)
        with self.assertRaises(ValueError):
            f.append(3,'buy',10)
        with self.assertRaises(ValueError):
            f.metrics()
