import unittest
from math import exp
from random import Random
from futures_lab.research_logistic import probabilities

class LogisticOptimizationTests(unittest.TestCase):
    def test_softmax_parity(self):
        rng=Random(42)
        for _ in range(100):
            x=[rng.uniform(-5,5) for _ in range(9)]
            weights=[[rng.uniform(-2,2) for _ in x] for _ in range(3)]
            z=[sum(a*b for a,b in zip(w,x)) for w in weights]
            e=[exp(v-max(z)) for v in z]
            self.assertEqual(probabilities(weights,x),tuple(v/sum(e) for v in e))
