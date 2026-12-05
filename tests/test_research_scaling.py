import unittest
from unittest.mock import patch
from futures_lab.research_scaling import scaling_report

class ScalingTests(unittest.TestCase):
    def test_median(self):
        def report(t):
            return {"models":{"forest":{"fit_seconds":t,"predict_seconds":t/2}}}
        with patch("futures_lab.research_scaling.profile_models",side_effect=[report(t) for t in (3,1,2,9,5,7)]) as p:
            r=scaling_report(sizes=(20,10),queries=2,repeats=3)
        self.assertEqual(p.call_count,6)
        self.assertEqual([x["rows"] for x in r["results"]],[10,20])
        self.assertEqual([x["models"]["forest"]["fit_seconds"] for x in r["results"]],[2,7])
        self.assertFalse(r["training_approved"])
    def test_limits(self):
        for options in ({"sizes":(501,)},{"sizes":(10,10)},{"repeats":0},{"queries":1001}):
            with self.assertRaises(ValueError):
                scaling_report(**options)
