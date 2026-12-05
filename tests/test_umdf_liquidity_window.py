import unittest
from fractions import Fraction
from futures_lab.umdf_order_book import Order
from futures_lab.umdf_sequenced_book import SequencedBook
from futures_lab.umdf_liquidity_window import liquidity_window

class WindowTests(unittest.TestCase):
    def test_weighted_window(self):
        book=SequencedBook(10)
        book.initialize(10,1,[Order("A","buy",100,5)])
        a=book.apply(10,2,[("change",Order("A","buy",100,9))])
        b=book.apply(10,3,[("change",Order("A","buy",100,8))])
        result=liquidity_window([a,b])
        self.assertEqual(result["relative_liquidity_pressure"],Fraction(3,5))
        self.assertEqual(result["observations"],2)
        self.assertFalse(result["training_approved"])
        self.assertFalse(result["wall_clock_verified"])
        for rows in ([b,a],[a,dict(b,sequence=4)],[a,dict(b,security_id=11)],[]):
            with self.assertRaises(ValueError):
                liquidity_window(rows)
