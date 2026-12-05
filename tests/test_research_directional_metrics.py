import unittest
from fractions import Fraction
from futures_lab.research_selective import selective_metrics

class DirectionalMetricsTests(unittest.TestCase):
    def test_distinct_outcomes(self):
        r=selective_metrics([1,-1,0,0,1,-1],[1,1,-1,0,None,-1])
        self.assertEqual(r["directional_signals"],4)
        self.assertEqual(r["directional_correct"],2)
        self.assertEqual(r["directional_wrong_way"],1)
        self.assertEqual(r["directional_flat_outcomes"],1)
        self.assertEqual(r["neutral_predictions"],1)
        self.assertEqual(r["abstained"],1)
        self.assertEqual(r["directional_accuracy"],Fraction(1,2))
        self.assertEqual(r["directional_coverage"],Fraction(2,3))
    def test_no_directional_signals(self):
        r=selective_metrics([0,1],[0,None])
        self.assertIsNone(r["directional_accuracy"])
        self.assertEqual(r["directional_coverage"],0)
        self.assertEqual(r["neutral_predictions"],1)
