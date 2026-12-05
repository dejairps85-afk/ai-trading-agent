import unittest
from types import SimpleNamespace
from futures_lab.research_event_benchmark import compare_events

class EventBenchmarkTests(unittest.TestCase):
    def test_real_classifiers_on_synthetic_events(self):
        prices=[25000+(i%12 if (i//12)%2==0 else 12-i%12) for i in range(240)]
        rows=[SimpleNamespace(symbol="WINJ25",security_id=42,trade_id=i,
            quantity=1+i%3,ticks=p) for i,p in enumerate(prices,1)]
        r=compare_events(rows,window=4,walk_forward=True)
        self.assertEqual(set(r["scores"]),{"majority","centroid","logistic","forest","boosting"})
        self.assertEqual(len(r["feature_names"]),8)
        self.assertEqual(r["purged"],1)
        self.assertEqual(r["purpose"],"EXPLORATORY_ONLY")
        self.assertFalse(r["training_approved"])
        self.assertFalse(r["performance_evidence"])
        self.assertFalse(r["final_test_used"])
        a=r["ensemble"]["agreement_75"]
        b=r["ensemble"]["agreement_100"]
        self.assertEqual(a["total"],r["validation_count"])
        self.assertEqual(b["total"],a["total"])
        self.assertLessEqual(b["accepted"],a["accepted"])
        self.assertEqual(a["accepted"]+a["abstained"],a["total"])
        self.assertEqual(b["accepted"]+b["abstained"],b["total"])
        self.assertFalse(r["ensemble"]["agreement_is_probability"])
        self.assertIn("accuracy",r["persistence"])
        self.assertEqual(len(r["walk_forward"]["folds"]),5)
        self.assertEqual(r["walk_forward"]["agreement_75"]["total"],30)
        self.assertFalse(r["walk_forward"]["performance_evidence"])
