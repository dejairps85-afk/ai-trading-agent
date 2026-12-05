import unittest
from fractions import Fraction as F
from futures_lab.research_volume_profile import volume_profile

class ProfileTests(unittest.TestCase):
    def test_profile(self):
        r=volume_profile([(100,2,"BUY"),(101,5,"SELL"),(102,3,"RLP")])
        self.assertEqual(r["vwap_ticks"],F(1011,10))
        self.assertEqual(r["poc_ticks"],101)
        self.assertEqual((r["val_ticks"],r["vah_ticks"]),(101,102))
        self.assertEqual(r["value_coverage"],F(4,5))
        self.assertEqual(r["delta"],-3)
        self.assertEqual(r["aggression_coverage"],F(7,10))
        self.assertFalse(r["live_approved"])
    def test_tie(self):
        r=volume_profile([(101,1,"UNKNOWN"),(100,1,"BUY")])
        self.assertEqual(r["poc_ticks"],100)
    def test_invalid(self):
        for trades in ([],[(100,0,"BUY")],[(True,1,"BUY")],[(100,1,"OTHER")]):
            with self.assertRaises(ValueError):
                volume_profile(trades)
