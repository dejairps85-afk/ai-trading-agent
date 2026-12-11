import unittest
from unittest.mock import patch
from futures_lab.research_pretrade_benchmark import compare_pretrade

class PretradeBenchmarkTests(unittest.TestCase):
    def test_holdout_isolation(self):
        rows=[dict(schema="quote_inferred_pretrade_v1",security_id=1,
                   aggressor_verified=False,training_approved=False,
                   start_ns=i*10,end_ns=(i+1)*10,end_ticks=100+i,
                   inputs=(1,2,3,4,5,6)) for i in range(15)]
        with patch("futures_lab.research_pretrade_benchmark.benchmark",return_value={}) as model, patch("futures_lab.research_pretrade_benchmark.evaluate_ensemble",return_value={}) as ensemble:
            report=compare_pretrade(rows,symbol="WINJ25",security_id=1,horizon=1,
                       threshold_ticks=1,validation_start=50,test_start=100)
            train,val=model.call_args.args
            self.assertEqual(ensemble.call_args.args,(train,val))
            self.assertTrue(all(r.label_end_ns<=50 for r in train))
            self.assertTrue(all(r.label_end_ns<=100 for r in val))
            self.assertEqual(train[0].inputs,(1,2,3,4,5,6,0,0))
            self.assertFalse(report["final_test_used"])
