import unittest
from decimal import Decimal
from futures_lab.research_samples import Sample
from futures_lab.research_latency import Quote
from futures_lab.research_backtest import backtest

class BacktestTests(unittest.TestCase):
    def run_case(self,extra=(),**kwargs):
        rows=[Sample("WINZ26",i*10,i*10+2,i*10+3,((10 if i%2 else -10),0,0,0,0,0,0,0),(1 if i%2 else -1)) for i in range(24)]
        quotes=[Quote("WINZ26",t,100,101,5,5) for t in range(200)]
        options=dict(start_ns=0,stop_ns=200,train_ns=80,test_ns=40,holdout_start_ns=200,initial_equity=Decimal(100),max_drawdown=Decimal(100),max_quantity=1,quantity=1,holding_ns=2,latency_ns=1,timeout_ns=0,tick_value=Decimal(1),fee_per_side=Decimal(0),slippage_ticks=0)
        options.update(kwargs)
        return backtest(rows,quotes+list(extra),**options)
    def test_integration(self):
        r=self.run_case()
        self.assertEqual(r["fold_count"],3)
        self.assertEqual(r["classification"]["total"],12)
        self.assertTrue(any(x["status"]=="closed" for x in r["replay"]["reports"]))
        self.assertFalse(r["training_approved"])
    def test_holdout_quotes(self):
        self.assertEqual(self.run_case(),self.run_case([Quote("WINZ26",200,1,2,5,5)]))
    def test_boundary(self):
        with self.assertRaises(ValueError):
            self.run_case(holdout_start_ns=199)
    def test_stress_integration(self):
        from futures_lab.research_stress import Stress
        scenarios=(Stress("baseline"),Stress("cost",extra_fee_per_side=Decimal(1)))
        r=self.run_case(stress_scenarios=scenarios)
        self.assertEqual(r["stress"]["scenarios"]["baseline"],r["financial"])
        self.assertLess(r["stress"]["scenarios"]["cost"]["net"],r["financial"]["net"])
        self.assertEqual(r,self.run_case([Quote("WINZ26",200,1,2,5,5)],stress_scenarios=scenarios))
    def test_invalid_stress(self):
        from futures_lab.research_stress import Stress
        with self.assertRaises(ValueError):
            self.run_case(stress_scenarios=(Stress("invalid",extra_latency_ns=-1),))
