import unittest
from types import SimpleNamespace
from futures_lab.research_event_benchmark import compare_events

class FeatureComparisonTests(unittest.TestCase):
    def test_same_partitions_for_both_feature_sets(self):
        rows=[SimpleNamespace(symbol="WINJ25",security_id=42,trade_id=i+1,
            quantity=1+i%3,ticks=25000+(i%12 if (i//12)%2==0 else 12-i%12))
            for i in range(240)]
        a=compare_events(rows,window=4,walk_forward=True)
        b=compare_events(rows,window=4,walk_forward=True,feature_set="path_v2")
        self.assertEqual(a["feature_set"],"original")
        self.assertEqual(b["feature_set"],"path_v2")
        self.assertEqual(b["feature_names"][3],"signed_path_efficiency")
        for key in ("train_count","validation_count","purged","persistence"):
            self.assertEqual(a[key],b[key])
        for x,y in zip(a["walk_forward"]["folds"],b["walk_forward"]["folds"]):
            for key in ("train_count","validation_count","purged","train_label_end","validation_start"):
                self.assertEqual(x[key],y[key])
        self.assertEqual(b["walk_forward"]["feature_set"],"path_v2")
        self.assertFalse(b["performance_evidence"])
