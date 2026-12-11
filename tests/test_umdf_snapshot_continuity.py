import unittest
from futures_lab.umdf_order_book import Order
from futures_lab.umdf_sequenced_book import SequencedBook
from futures_lab.umdf_liquidity_window import liquidity_window

class SnapshotContinuityTests(unittest.TestCase):
    def test_restart(self):
        book=SequencedBook(10)
        book.initialize(10,1,[Order("A","buy",100,5)])
        a=book.apply(10,2,[])
        book.initialize(10,2,[Order("A","buy",100,9)])
        b=book.apply(10,3,[])
        self.assertNotEqual(a["snapshot_id"],b["snapshot_id"])
        with self.assertRaises(ValueError):
            liquidity_window([a,b])
        c=book.apply(10,4,[])
        self.assertEqual(liquidity_window([b,c])["observations"],2)
