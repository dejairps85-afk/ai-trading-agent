import unittest
from unittest.mock import patch
from futures_lab.research_joint_inputs import FEATURES
from futures_lab.research_joint_benchmark import compare_joint_samples

class JointBenchmarkTests(unittest.TestCase):
    def test_paired_validation_only(self):
        def row(start):
            return dict(start_ns=start,end_ns=start+1,label_end_ns=start+2,
                        baseline=(1,1,1,0,0),augmented=(1,1,1,0,0,0,2),target=1)
        prepared=dict(mode="PAPER_ONLY",training_approved=False,identity=("WINZ26",1),
            baseline_features=FEATURES[:5],augmented_features=FEATURES,
            partitions=dict(train=dict(samples=(row(0),)),validation=dict(samples=(row(3),))))
        with patch("futures_lab.research_joint_benchmark.benchmark",return_value={'scores':{}}) as run, \
             patch("futures_lab.research_joint_benchmark.evaluate_ensemble",return_value={'directional_signals':1}) as ensemble:
            result=compare_joint_samples(prepared)
            self.assertEqual(run.call_count,2)
            self.assertEqual(ensemble.call_args_list,run.call_args_list)
            self.assertEqual(result['ensembles'],{'baseline':{'directional_signals':1},'augmented':{'directional_signals':1}})
            a,b=run.call_args_list
            self.assertEqual(a.args[0][0].inputs[:5],b.args[0][0].inputs[:5])
            self.assertEqual(a.args[0][0].inputs[5:],(0,0,0))
            self.assertEqual(b.args[0][0].inputs[7:],(0,))
            self.assertEqual(a.args[1][0].target,b.args[1][0].target)
        self.assertFalse(result["final_test_used"])
        self.assertFalse(result["training_approved"])
