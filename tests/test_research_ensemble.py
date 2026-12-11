import unittest
from fractions import Fraction
from futures_lab.research_ensemble import Ensemble

class Fixed:
    def __init__(self,value):
        self.value=value
    def predict(self,inputs):
        return self.value

class EnsembleTests(unittest.TestCase):
    def decision(self,*votes):
        return Ensemble(tuple(Fixed(v) for v in votes)).decide(())
    def test_consensus(self):
        d=self.decision(1,1,1,-1)
        self.assertEqual(d.direction,1)
        self.assertEqual(d.agreement,Fraction(3,4))
    def test_abstention(self):
        self.assertIsNone(self.decision(1,1,-1,-1).direction)
    def test_neutral(self):
        self.assertEqual(self.decision(0,0,0,1).direction,0)
    def test_invalid(self):
        with self.assertRaises(ValueError):
            Ensemble((Fixed(1),)).decide((),min_agreement=Fraction(1,2))
