import unittest
from fractions import Fraction
from futures_lab.umdf_ofi import ranked_ofi,normalized_ofi

class OFITest(unittest.TestCase):
    def test_same_price(self):
        a=(((100,10),),((101,10),))
        b=(((100,15),),((101,7),))
        self.assertEqual(ranked_ofi(a,b,2),(8,None))
        self.assertEqual(normalized_ofi(a,b,1),(Fraction(8,21),))
    def test_price_moves(self):
        a=(((100,10),),((102,20),))
        b=(((101,7),),((103,30),))
        self.assertEqual(ranked_ofi(a,b,1),(27,))
        self.assertEqual(ranked_ofi(b,a,1),(-27,))
