import unittest
from futures_lab.research_large_lots import large_lots

class LargeLotsTest(unittest.TestCase):
    def test_threshold(self):
        self.assertEqual(large_lots("DOLZ26",[("buy",49),("sell",100)],[("buy",50),("unknown",100)]),dict(book_buy=0,book_sell=100,trade_buy=50,trade_sell=0,trade_unknown=100))
    def test_mini_rejected(self):
        with self.assertRaises(ValueError):
            large_lots("WDOZ26",[],[])
