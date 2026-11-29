import unittest
from types import SimpleNamespace
from futures_lab.research_event_walk import walk_events
from futures_lab.research_trade_windows import event_samples
from futures_lab.research_baseline import fit_majority, classification_metrics

class WalkMajorityTests(unittest.TestCase):
    def test_reference_uses_only_purged_training_labels(self):
        rows=[SimpleNamespace(symbol="WINJ25",security_id=42,trade_id=i+1,
            quantity=1+i%3,ticks=25000+(i%12 if (i//12)%2==0 else 12-i%12))
            for i in range(240)]
        result=walk_events(rows,window=4)
        samples=event_samples(rows,window=4)["samples"]
        actual,predicted=[],[]
        for k,fold in enumerate(result["folds"],5):
            start,end=len(samples)*k//10,len(samples)*(k+1)//10
            train=[SimpleNamespace(target=s["target"]) for s in samples[:start]
                if s["label_end"]<=samples[start]["start"]]
            ref=fit_majority(train)
            a=[s["target"] for s in samples[start:end]]
            self.assertEqual(fold["majority_class"],ref)
            self.assertEqual(fold["majority"],classification_metrics(a,[ref]*len(a)))
            actual.extend(a)
            predicted.extend([ref]*len(a))
        self.assertEqual(result["majority"],classification_metrics(actual,predicted))
