import unittest
from futures_lab.research_samples import Sample
from futures_lab.research_forest import fit_forest

class ForestTests(unittest.TestCase):
    def rows(self):
        return [Sample("WINZ26",i,i+1,i+2,(x,0,0,0,0,0,0,0),y) for i,(x,y) in enumerate([(-10,-1),(-9,-1),(0,1),(1,1),(9,-1),(10,-1)]*8)]
    def test_nonlinear(self):
        m=fit_forest(self.rows(),features=8)
        self.assertEqual([m.predict((x,0,0,0,0,0,0,0)) for x in (-9,0,9)],[-1,1,-1])
    def test_reproducible(self):
        self.assertEqual(fit_forest(self.rows()),fit_forest(self.rows()))
    def test_invalid(self):
        with self.assertRaises(ValueError):
            fit_forest(self.rows(),trees=0)
    def test_single_class(self):
        with self.assertRaises(ValueError):
            fit_forest(self.rows()[:2])
