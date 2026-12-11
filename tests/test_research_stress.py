import unittest
from decimal import Decimal as D
from futures_lab.research_samples import Sample
from futures_lab.research_latency import Quote
from futures_lab.research_stress import Stress,stress_test

class StressTests(unittest.TestCase):
    def run_case(self,scenarios):
        s=Sample("WINZ26",0,10,30,(0,)*8,1)
        quotes=[Quote("WINZ26",t,100,101,5,5) for t in range(11,25)]
        return stress_test([(s,1)],quotes,scenarios,initial_equity=D(100),max_drawdown=D(50),max_quantity=1,quantity=1,holding_ns=5,latency_ns=1,timeout_ns=0,tick_value=D(1),fee_per_side=D(0),slippage_ticks=0)
    def test_costs(self):
        r=self.run_case([Stress("base"),Stress("cost",extra_slippage_ticks=2,extra_fee_per_side=D(1))])["scenarios"]
        self.assertEqual(r["base"]["net"],D(-1))
        self.assertEqual(r["cost"]["net"],D(-7))
    def test_latency(self):
        r=self.run_case([Stress("delay",extra_latency_ns=20)])
        self.assertEqual(r["scenarios"]["delay"]["status_counts"],{"no_entry":1})
    def test_duplicate(self):
        with self.assertRaises(ValueError):
            self.run_case([Stress("same"),Stress("same")])
    def test_negative(self):
        with self.assertRaises(ValueError):
            self.run_case([Stress("bad",extra_slippage_ticks=-1)])
