import unittest
from fractions import Fraction
from types import SimpleNamespace
from futures_lab.research_baseline import fit_majority,evaluate_baseline,classification_metrics

class BaselineTests(unittest.TestCase):
    def samples(self,*targets):
        return [SimpleNamespace(target=t) for t in targets]
    def test_training_only(self):
        result=evaluate_baseline(self.samples(1,1,0),self.samples(-1,-1,1))
        self.assertEqual(result["accuracy"],Fraction(1,3))
        self.assertEqual(result["balanced_accuracy"],Fraction(1,2))
        self.assertFalse(result["training_approved"])
    def test_tie(self):
        self.assertEqual(fit_majority(self.samples(-1,0,1)),0)
    def test_empty(self):
        with self.assertRaises(ValueError):
            fit_majority([])
    def test_invalid(self):
        with self.assertRaises(ValueError):
            classification_metrics([True],[1])
    def test_lengths(self):
        with self.assertRaises(ValueError):
            classification_metrics([1,0],[1])
