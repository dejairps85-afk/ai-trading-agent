import unittest
from fractions import Fraction
from random import Random
from futures_lab.research_boosting import stump,apply_stump

class PrefixTests(unittest.TestCase):
    def test_objective(self):
        rng=Random(42)
        for _ in range(30):
            xs=[tuple(Fraction(rng.randrange(5)) for _ in range(3)) for i in range(20)]
            ys=[rng.uniform(-1,1) for x in xs]
            def loss(groups):
                return sum(sum((v-sum(g)/len(g))**2 for v in g) for g in groups)
            expected=loss([ys])
            for j in range(3):
                for cut in sorted({x[j] for x in xs})[:-1]:
                    expected=min(expected,loss([[y for x,y in zip(xs,ys) if x[j]<=cut],[y for x,y in zip(xs,ys) if x[j]>cut]]))
            model=stump(xs,ys)
            self.assertAlmostEqual(sum((y-apply_stump(model,x))**2 for x,y in zip(xs,ys)),expected,places=10)
    def test_constant(self):
        self.assertIsNone(stump([(1,),(1,)],[0.2,-0.2])[1])
