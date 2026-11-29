import unittest
from fractions import Fraction
from futures_lab.umdf_order_book import Order
from futures_lab.umdf_sequenced_book import SequencedBook
from futures_lab.umdf_liquidity_context import liquidity_context

class ContextTests(unittest.TestCase):
    def test_exact_endpoint(self):
        book=SequencedBook(10)
        book.initialize(10,1,[Order("A","buy",100,5),Order("B","sell",101,5)])
        a=book.apply(10,2,[("change",Order("A","buy",100,8))])
        result=liquidity_context([a],book)
        self.assertEqual(result["book_metrics"].imbalance,Fraction(3,13))
        self.assertEqual(result["window"]["relative_liquidity_pressure"],1)
        self.assertFalse(result["training_approved"])
        book.apply(10,3,[])
        with self.assertRaises(ValueError):
            liquidity_context([a],book)
    def test_reset_and_invalid(self):
        book=SequencedBook(10)
        orders=[Order("A","buy",100,5),Order("B","sell",101,5)]
        book.initialize(10,1,orders)
        a=book.apply(10,2,[])
        book.initialize(10,2,orders)
        with self.assertRaises(ValueError):
            liquidity_context([a],book)
        b=book.apply(10,3,[])
        with self.assertRaises(ValueError):
            book.apply(10,5,[])
        with self.assertRaises(RuntimeError):
            liquidity_context([b],book)
