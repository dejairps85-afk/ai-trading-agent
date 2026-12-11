import unittest
from futures_lab.research_samples import Sample
from futures_lab.research_logistic import fit_logistic

class LogisticTests(unittest.TestCase):
    def sample(self,x,y):
        return Sample("WINZ26",0,1,2,(x,0,0,0,0,0,0,0),y)
    def test_learning(self):
        model=fit_logistic([self.sample(-10,-1),self.sample(-8,-1),self.sample(8,1),self.sample(10,1)])
        self.assertEqual(model.predict((-9,0,0,0,0,0,0,0)),-1)
        self.assertEqual(model.predict((9,0,0,0,0,0,0,0)),1)
        self.assertAlmostEqual(sum(model.predict_proba((9,0,0,0,0,0,0,0))),1)
    def test_three_classes(self):
        model=fit_logistic([self.sample(-10,-1),self.sample(0,0),self.sample(10,1)],epochs=500)
        self.assertEqual(model.predict((0,0,0,0,0,0,0,0)),0)
    def test_single_class(self):
        with self.assertRaises(ValueError):
            fit_logistic([self.sample(1,1)])
    def test_invalid_settings(self):
        with self.assertRaises(ValueError):
            fit_logistic([],epochs=0)
