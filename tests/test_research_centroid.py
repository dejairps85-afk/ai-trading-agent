import unittest
from fractions import Fraction
from futures_lab.research_samples import Sample
from futures_lab.research_centroid import fit_centroid,compare_validation

class CentroidTests(unittest.TestCase):
    def sample(self,x,y,t):
        return Sample("WINZ26",t,t+1,t+2,(x,0,0,0,0,0,0,0),y)
    def train(self):
        return [self.sample(1,-1,0),self.sample(2,-1,2),self.sample(9,1,4),self.sample(10,1,6)]
    def test_learns(self):
        model=fit_centroid(self.train())
        self.assertEqual(model.predict((8,0,0,0,0,0,0,0)),1)
        self.assertEqual(model.predict((3,0,0,0,0,0,0,0)),-1)
    def test_comparison(self):
        r=compare_validation(self.train(),[self.sample(3,-1,10),self.sample(8,1,12)])
        self.assertEqual(r["model"]["accuracy"],1)
        self.assertEqual(r["baseline"]["accuracy"],Fraction(1,2))
        self.assertFalse(r["training_approved"])
    def test_overlap(self):
        with self.assertRaises(ValueError):
            compare_validation(self.train(),[self.sample(3,-1,7)])
    def test_single_class(self):
        with self.assertRaises(ValueError):
            fit_centroid(self.train()[:2])
    def test_constant(self):
        with self.assertRaises(ValueError):
            fit_centroid([self.sample(1,-1,0),self.sample(1,1,2)])
