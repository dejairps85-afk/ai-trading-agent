import unittest
from unittest.mock import patch
from types import SimpleNamespace
from futures_lab.research_joint_samples import prepare_joint_samples

class JointSamplesTests(unittest.TestCase):
    def test_paired_split(self):
        windows=[]
        for i in range(12):
            row=dict(symbol="WINZ26",security_id=1,start_ns=i*10,end_ns=(i+1)*10,
                     inputs=(1,1,1,0,0,None if i==1 else 0,1),
                     missing_features=("liquidity_pressure",) if i==1 else ())
            windows.append(dict(row=row,trade_window=SimpleNamespace(end_ticks=100+i)))
        with patch("futures_lab.research_joint_samples.joint_inputs",side_effect=lambda j:j["row"]):
            result=prepare_joint_samples(windows,horizon=1,threshold_ticks=1,
                                         validation_start=40,test_start=80)
        self.assertEqual(result["purged"],2)
        self.assertEqual(result["partitions"]["train"]["excluded"],1)
        for partition in result["partitions"].values():
            for sample in partition["samples"]:
                self.assertEqual(sample["baseline"],sample["augmented"][:5])
                self.assertEqual(sample["target"],1)
        self.assertFalse(result["training_approved"])
