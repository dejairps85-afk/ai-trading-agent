import unittest
from decimal import Decimal
from futures_lab.research_samples import Sample
from futures_lab.research_latency import Quote
from futures_lab.research_signal_execution import simulate_signal

class SignalExecutionTests(unittest.TestCase):
    def run_signal(self,direction,quotes):
        s=Sample("WINZ26",0,10,20,(0,)*8,1)
        return simulate_signal(s,direction,quotes,holding_ns=5,latency_ns=1,timeout_ns=0,quantity=1,tick_value=Decimal("1"),fee_per_side=Decimal("0.5"),slippage_ticks=1)
    def quotes(self):
        return [Quote("WINZ26",10,90,91,5,5),Quote("WINZ26",11,100,101,5,5),Quote("WINZ26",17,110,111,5,5)]
    def test_costs(self):
        r=self.run_signal(1,self.quotes())
        self.assertEqual(r["entry"],(11,101))
        self.assertEqual(r["exit"],(17,110))
        self.assertEqual(r["result"].net,Decimal("6"))
    def test_unclosed(self):
        self.assertEqual(self.run_signal(1,self.quotes()[:2])["status"],"unclosed")
    def test_no_entry(self):
        self.assertEqual(self.run_signal(1,self.quotes()[:1])["status"],"no_entry")
    def test_abstention(self):
        self.assertEqual(self.run_signal(None,[])["status"],"abstained")
    def test_neutral(self):
        self.assertEqual(self.run_signal(0,[])["status"],"neutral")
