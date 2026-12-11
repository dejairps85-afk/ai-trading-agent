import unittest
from fractions import Fraction
from futures_lab.research_selective import selective_metrics,evaluate_ensemble
from futures_lab.research_samples import Sample

class SelectiveTests(unittest.TestCase):
    def test_partial(self):
        r=selective_metrics([1,-1,0,1],[1,None,0,-1])
        self.assertEqual(r["coverage"],Fraction(3,4))
        self.assertEqual(r["selective_accuracy"],Fraction(2,3))
        self.assertEqual(r["correct_fraction_all"],Fraction(1,2))
        self.assertEqual(r["coverage_by_class"][-1],0)
    def test_all_abstain(self):
        r=selective_metrics([1,0],[None,None])
        self.assertIsNone(r["selective_accuracy"])
        self.assertIsNone(r["accepted_metrics"])
        self.assertEqual(r["abstention_rate"],1)
    def test_invalid(self):
        with self.assertRaises(ValueError):
            selective_metrics([1],[True])
    def test_integration(self):
        def sample(x,y,t):
            return Sample("WINZ26",t,t+1,t+2,(x,0,0,0,0,0,0,0),y)
        train=[sample(-10,-1,0),sample(-8,-1,2),sample(8,1,4),sample(10,1,6)]
        r=evaluate_ensemble(train,[sample(-9,-1,10),sample(9,1,12)])
        self.assertEqual(r["total"],2)
        self.assertEqual(r["selective_accuracy"],1)
        self.assertFalse(r["training_approved"])
    def test_overlap(self):
        s=Sample("WINZ26",0,1,2,(0,)*8,0)
        with self.assertRaises(ValueError):
            evaluate_ensemble([s],[s])
