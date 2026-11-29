import unittest
from types import SimpleNamespace
from futures_lab.research_event_walk import walk_events

class EventWalkTests(unittest.TestCase):
    def test_expanding_purged_folds(self):
        prices=[25000+(i%12 if (i//12)%2==0 else 12-i%12) for i in range(240)]
        rows=[SimpleNamespace(symbol="WINJ25",security_id=42,trade_id=i,
            quantity=1+i%3,ticks=p) for i,p in enumerate(prices,1)]
        r=walk_events(rows,window=4)
        self.assertEqual(len(r["folds"]),5)
        self.assertEqual(r["agreement_75"]["total"],30)
        self.assertLessEqual(r["agreement_100"]["accepted"],r["agreement_75"]["accepted"])
        counts=[]
        for f in r["folds"]:
            self.assertLessEqual(f["train_label_end"],f["validation_start"])
            self.assertEqual(f["purged"],1)
            counts.append(f["train_count"])
        self.assertEqual(counts,sorted(set(counts)))
        self.assertEqual(sum(f["validation_count"] for f in r["folds"]),30)
        self.assertFalse(r["final_test_used"])
        self.assertFalse(r["performance_evidence"])
        self.assertFalse(r["training_approved"])
