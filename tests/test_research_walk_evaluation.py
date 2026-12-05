import unittest
from dataclasses import replace
from futures_lab.research_samples import Sample
from futures_lab.research_walk_evaluation import evaluate_walk

class WalkEvaluationTests(unittest.TestCase):
    def rows(self):
        return [Sample("WINZ26",i,i+1,i+1,((10 if i%2 else -10),0,0,0,0,0,0,0),(1 if i%2 else -1)) for i in range(24)]
    def run_walk(self,rows,**kwargs):
        options=dict(start_ns=0,stop_ns=20,train_ns=8,test_ns=4,holdout_start_ns=20)
        options.update(kwargs)
        return evaluate_walk(rows,**options)
    def test_rolling(self):
        r=self.run_walk(self.rows())
        self.assertEqual(len(r["folds"]),3)
        self.assertEqual(r["aggregate"]["total"],12)
        self.assertFalse(r["final_test_used"])
        self.assertFalse(r["training_approved"])
    def test_holdout_excluded(self):
        rows=self.rows()
        changed=[replace(s,target=99) if s.start_ns>=20 else s for s in rows]
        self.assertEqual(self.run_walk(rows),self.run_walk(changed))
    def test_holdout_boundary(self):
        with self.assertRaises(ValueError):
            self.run_walk(self.rows(),stop_ns=24)
    def test_mixed_contract(self):
        rows=self.rows()
        rows[0]=replace(rows[0],symbol="WDOZ26")
        with self.assertRaises(ValueError):
            self.run_walk(rows)
