import unittest
from fractions import Fraction as F
from futures_lab.research_absorption_candidate import absorption_candidate

class AbsorptionTests(unittest.TestCase):
    def run_case(self,rows):
        return absorption_candidate(rows,min_volume=10,min_coverage=F(4,5),
            min_delta_ratio=F(1,2),min_run=2,max_range_ticks=1,max_window_ns=10)
    def test_both_sides(self):
        for side,expected in (("BUY","possible_sell_absorption"),("SELL","possible_buy_absorption")):
            r=self.run_case([(1,100,5,side,"A"),(2,101,5,side,"B")])
            self.assertEqual(r["candidate"],expected)
            self.assertIsNone(r["direction"])
            self.assertFalse(r["book_confirmation"])
    def test_range(self):
        self.assertEqual(self.run_case([(1,100,5,"BUY",None),(2,103,5,"BUY",None)])["reason"],"price_not_contained")
    def test_coverage(self):
        self.assertEqual(self.run_case([(1,100,5,"BUY",None),(2,100,5,"RLP",None)])["reason"],"low_coverage")
    def test_duration(self):
        self.assertEqual(self.run_case([(1,100,5,"BUY",None),(12,100,5,"BUY",None)])["reason"],"window_too_long")
