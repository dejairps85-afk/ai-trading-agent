import unittest
from decimal import Decimal
from futures_lab.research_samples import Sample
from futures_lab.research_latency import Quote
from futures_lab.research_signal_replay import replay_signals

class ReplayTests(unittest.TestCase):
    def run_replay(self,ends,quotes,**kwargs):
        options=dict(initial_equity=Decimal(100),max_drawdown=Decimal(5),max_quantity=1,quantity=1,holding_ns=5,latency_ns=1,timeout_ns=0,tick_value=Decimal(1),fee_per_side=Decimal(0),slippage_ticks=0)
        options.update(kwargs)
        signals=[(Sample("WINZ26",t-1,t,t+1,(0,)*8,1),1) for t in ends]
        return replay_signals(signals,quotes,**options)
    def quotes(self):
        return [Quote("WINZ26",11,100,101,5,5),Quote("WINZ26",17,90,91,5,5)]
    def test_drawdown(self):
        r=self.run_replay([10,20],self.quotes())
        self.assertEqual(r["halt"],"capital_limit")
        self.assertEqual(r["realized_equity"],89)
        self.assertEqual(len(r["reports"]),1)
    def test_unresolved(self):
        r=self.run_replay([10,20],self.quotes()[:1])
        self.assertEqual(r["halt"],"unresolved_position")
    def test_busy(self):
        r=self.run_replay([10,12],self.quotes(),max_drawdown=Decimal(50))
        self.assertEqual(r["reports"][1]["status"],"busy")
    def test_quantity(self):
        with self.assertRaises(ValueError):
            self.run_replay([10],self.quotes(),quantity=2)
    def test_order(self):
        with self.assertRaises(ValueError):
            self.run_replay([12,10],self.quotes())
