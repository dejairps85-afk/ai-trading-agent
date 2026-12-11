import unittest
from futures_lab.research_samples import Sample
from futures_lab.research_boosting import fit_boosting

class BoostingTests(unittest.TestCase):
    def rows(self):
        return [Sample("WINZ26",i,i+1,i+2,(x,0,0,0,0,0,0,0),y) for i,(x,y) in enumerate([(-10,-1),(-9,-1),(0,0),(1,0),(9,1),(10,1)])]
    def test_classes(self):
        model=fit_boosting(self.rows())
        self.assertEqual([model.predict((x,0,0,0,0,0,0,0)) for x in (-9,0,9)],[-1,0,1])
        self.assertAlmostEqual(sum(model.predict_proba((0,0,0,0,0,0,0,0))),1)
    def test_deterministic(self):
        self.assertEqual(fit_boosting(self.rows()),fit_boosting(self.rows()))
    def test_invalid(self):
        with self.assertRaises(ValueError):
            fit_boosting(self.rows(),rounds=0)
    def test_single_class(self):
        with self.assertRaises(ValueError):
            fit_boosting(self.rows()[:2])
