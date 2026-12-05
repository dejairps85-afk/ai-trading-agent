import unittest
from fractions import Fraction
from futures_lab.umdf_order_book import Order
from futures_lab.umdf_sequenced_book import SequencedBook
from futures_lab.umdf_liquidity_features import liquidity_features

class LiquidityFeatureTests(unittest.TestCase):
    def test_guarded_features(self):
        book=SequencedBook(10)
        book.initialize(10,1,[Order("A","buy",100,5),Order("B","sell",101,5)])
        report=book.apply(10,2,[("change",Order("A","buy",100,8)),("change",Order("B","sell",101,4))])
        result=liquidity_features(report)
        self.assertEqual(result["relative_liquidity_pressure"],Fraction(1))
        self.assertFalse(result["training_approved"])
        report=book.apply(10,3,[("change",Order("A","buy",99,8))])
        self.assertIsNone(liquidity_features(report)["relative_liquidity_pressure"])
    def test_invalid(self):
        with self.assertRaises(ValueError):
            liquidity_features(dict(mode="LIVE",training_approved=False))
