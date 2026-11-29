import unittest
from futures_lab.umdf_order_book import Order
from futures_lab.umdf_sequenced_book import SequencedBook

class GuardedLiquidityTests(unittest.TestCase):
    def test_report_and_gap(self):
        book=SequencedBook(10)
        book.initialize(10,100,[Order("A","buy",100,5)])
        result=book.apply(10,101,[("change",Order("A","buy",100,8))])
        self.assertEqual(result["changes"]["buy"]["increased"],3)
        self.assertEqual(result["sequence"],101)
        self.assertEqual(result["security_id"],10)
        self.assertFalse(result["wire_sequence_verified"])
        self.assertFalse(result["training_approved"])
        with self.assertRaises(ValueError):
            book.apply(10,103,[("change",Order("A","buy",100,9))])
        with self.assertRaises(RuntimeError):
            book.apply(10,102,[])
        book.initialize(10,104,[Order("A","buy",100,9)])
        self.assertEqual(book.apply(10,105,[])["sequence"],105)
