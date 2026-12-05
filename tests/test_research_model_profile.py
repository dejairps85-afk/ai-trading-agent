import unittest
from futures_lab.research_model_profile import profile_models

class ModelProfileTests(unittest.TestCase):
    def test_profile(self):
        r=profile_models(rows=12,queries=5)
        self.assertEqual(set(r["models"]),{"centroid","logistic","forest","boosting"})
        self.assertFalse(r["training_approved"])
        for m in r["models"].values():
            self.assertEqual(m["prediction_count"],5)
            self.assertGreaterEqual(m["fit_seconds"],0)
            self.assertGreaterEqual(m["predict_seconds"],0)
    def test_budget(self):
        for rows,queries in ((501,1),(2,1),(10,1001),(True,1)):
            with self.assertRaises(ValueError):
                profile_models(rows=rows,queries=queries)
