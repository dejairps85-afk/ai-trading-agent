import unittest
from dataclasses import replace
from futures_lab.research_samples import Sample
from futures_lab.research_benchmark import benchmark

class BenchmarkTests(unittest.TestCase):
    def sample(self,x,y,t):
        return Sample("WINZ26",t,t+1,t+2,(x,0,0,0,0,0,0,0),y)
    def train(self):
        return [self.sample(-10,-1,0),self.sample(-8,-1,2),self.sample(8,1,4),self.sample(10,1,6)]
    def test_comparison(self):
        r=benchmark(self.train(),[self.sample(-9,-1,10),self.sample(9,1,12)])
        self.assertEqual(set(r["scores"]),{"majority","centroid","logistic","forest","boosting"})
        self.assertEqual(r["scores"]["logistic"]["accuracy"],1)
        self.assertEqual(r["scores"]["centroid"]["accuracy"],1)
        self.assertFalse(r["final_test_used"])
        self.assertFalse(r["training_approved"])
    def test_overlap(self):
        with self.assertRaises(ValueError):
            benchmark(self.train(),[self.sample(9,1,7)])
    def test_contract(self):
        with self.assertRaises(ValueError):
            benchmark(self.train(),[replace(self.sample(9,1,10),symbol="WDOZ26")])
    def test_invalid_horizon(self):
        with self.assertRaises(ValueError):
            benchmark(self.train(),[replace(self.sample(9,1,10),label_end_ns=9)])

    def test_forest_metrics(self):
        r=benchmark(self.train(),[self.sample(-9,-1,10),self.sample(9,1,12)])
        self.assertEqual(sum(map(sum,r["scores"]["forest"]["confusion"])),2)
        self.assertFalse(r["scores"]["forest"]["training_approved"])

    def test_boosting_metrics(self):
        r=benchmark(self.train(),[self.sample(-9,-1,10),self.sample(9,1,12)])
        self.assertEqual(r["scores"]["boosting"]["accuracy"],1)
        self.assertFalse(r["final_test_used"])
