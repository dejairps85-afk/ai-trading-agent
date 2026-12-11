import unittest
from dataclasses import replace
from decimal import Decimal as D
from futures_lab.research_learning_gate import Evaluation,screen_challenger

class LearningGateTests(unittest.TestCase):
    def setUp(self):
        self.a=Evaluation("a","data",20,30,10,100,D("100"),D("30"))
        self.b=replace(self.a,model_id="b",net=D("150"),drawdown=D("20"))
    def screen(self,b):
        return screen_challenger(self.a,b,min_trades=50,min_improvement=D("20"),max_drawdown=D("40"))
    def test_pass_not_deploy(self):
        r=self.screen(self.b)
        self.assertTrue(r["screen_passed"])
        self.assertFalse(r["deployment_approved"])
    def test_reject(self):
        for b in (replace(self.b,trades=2),replace(self.b,net=D("110")),replace(self.b,drawdown=D("31"))):
            self.assertFalse(self.screen(b)["screen_passed"])
    def test_invalid(self):
        for b in (replace(self.b,train_end_ns=20),replace(self.b,dataset_id="other"),self.a):
            with self.assertRaises(ValueError): self.screen(b)
