import unittest
from unittest.mock import patch
from futures_lab.research_samples import Sample
from futures_lab.research_retrain_cycle import retrain_cycle

class RetrainTests(unittest.TestCase):
    def test_boundaries(self):
        rows=[Sample("WINZ26",t,t+1,t+2,(0,)*8,1 if t%2 else -1)
              for t in (1,4,8,10,13,19)]
        with patch("futures_lab.research_retrain_cycle.fit_ensemble") as fit:
            fit.return_value.decide.return_value.direction=1
            r=retrain_cycle(rows,symbol="WINZ26",validation_start_ns=10,cutoff_ns=20,min_samples=2)
            self.assertEqual([s.start_ns for s in fit.call_args.args[0]],[1,4])
            self.assertEqual(r["validation_count"],2)
            self.assertEqual(r["validation_correct"],1)
            self.assertFalse(r["deployment_approved"])
    def test_empty(self):
        r=retrain_cycle([],symbol="WINZ26",validation_start_ns=10,cutoff_ns=20,min_samples=2)
        self.assertIsNone(r["candidate"])
