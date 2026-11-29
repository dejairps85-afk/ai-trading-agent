import unittest
from decimal import Decimal as D
from futures_lab.research_latency import Quote
from futures_lab.research_open_risk import adverse_excursion

class OpenRiskTests(unittest.TestCase):
    def measure(self,quotes,side="buy"):
        return adverse_excursion(quotes,symbol="WINZ26",side=side,entry=(1,101 if side=="buy" else 100),exit=(3,110 if side=="buy" else 111),quantity=1,tick_value=D(1),fee_per_side=D(0),slippage_ticks=0)
    def quotes(self):
        return [Quote("WINZ26",1,100,101,5,5),Quote("WINZ26",2,80,81,5,5),Quote("WINZ26",3,110,111,5,5)]
    def test_long(self):
        self.assertEqual(self.measure(self.quotes()),21)
    def test_short(self):
        self.assertEqual(self.measure(self.quotes(),"sell"),11)
    def test_missing(self):
        with self.assertRaises(ValueError):
            self.measure(self.quotes()[:2])
