import unittest
from decimal import Decimal as D
from futures_lab.research_samples import Sample
from futures_lab.research_latency import Quote
from futures_lab.research_signal_execution import simulate_signal

class PositionStopTests(unittest.TestCase):
    def run_case(self,depth=5,limit=D(5)):
        s=Sample("WINZ26",0,10,30,(0,)*8,1)
        quotes=[Quote("WINZ26",11,100,101,5,5),Quote("WINZ26",12,95,96,5,5),Quote("WINZ26",13,90,91,depth,5),Quote("WINZ26",22,110,111,5,5)]
        return simulate_signal(s,1,quotes,holding_ns=10,latency_ns=1,timeout_ns=0,quantity=1,tick_value=D(1),fee_per_side=D(0),slippage_ticks=0,max_position_loss=limit)
    def test_stop_gap(self):
        r=self.run_case()
        self.assertEqual(r["exit_reason"],"stop")
        self.assertEqual(r["exit"],(13,90))
        self.assertEqual(r["result"].net,D(-11))
    def test_no_liquidity(self):
        # Zero displayed depth is invalid under the existing quote contract.
        with self.assertRaises(ValueError):
            self.run_case(depth=0)
    def test_disabled(self):
        self.assertEqual(self.run_case(limit=None)["exit_reason"],"time")
    def test_invalid_limit(self):
        with self.assertRaises(ValueError):
            self.run_case(limit=D(0))
