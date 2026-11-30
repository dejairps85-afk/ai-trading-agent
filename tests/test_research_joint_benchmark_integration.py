"""Exercise actual model fits rather than mocked benchmark calls."""
import unittest
from futures_lab.research_joint_inputs import FEATURES
from futures_lab.research_joint_benchmark import compare_joint_samples

class JointBenchmarkIntegrationTests(unittest.TestCase):
    def test_real_models_on_synthetic_pairs(self):
        def row(t,y):
            base=(y,1,1,0,0)
            return dict(start_ns=t,end_ns=t+1,label_end_ns=t+2,
                        baseline=base,augmented=base+(y,2),target=y)
        prepared=dict(mode="PAPER_ONLY",training_approved=False,
            identity=("WINZ26",1),baseline_features=FEATURES[:5],
            augmented_features=FEATURES,partitions={
                "train":{"samples":tuple(row(i*2,y) for i,y in enumerate((-1,-1,1,1)))},
                "validation":{"samples":(row(10,-1),row(12,1))}})
        result=compare_joint_samples(prepared)
        for variant in ("baseline","augmented"):
            report=result["results"][variant]
            self.assertEqual(set(report["scores"]),{"majority","centroid","logistic","forest","boosting"})
            self.assertEqual(report["train_count"],4)
            self.assertEqual(report["validation_count"],2)
            for score in report["scores"].values():
                self.assertEqual(sum(map(sum,score["confusion"])),2)
            self.assertFalse(report["final_test_used"])
        for name,delta in result["deltas"].items():
            for metric in ("accuracy","balanced_accuracy"):
                self.assertEqual(delta[metric],
                    result["results"]["augmented"]["scores"][name][metric]-
                    result["results"]["baseline"]["scores"][name][metric])
        self.assertEqual(result["deltas"]["majority"]["accuracy"],0)
        self.assertFalse(result["performance_evidence"])
        self.assertFalse(result["training_approved"])
