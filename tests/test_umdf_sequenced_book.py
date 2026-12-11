import unittest
from futures_lab.umdf_sequenced_book import SequencedBook
from futures_lab.umdf_order_book import Order

class SequencedBookTests(unittest.TestCase):
    def test_gap_requires_snapshot(self):
        b=SequencedBook(42)
        o=Order(1,"buy",100,2)
        b.initialize(42,10,[o])
        b.apply(42,11,[("change",Order(1,"buy",100,3))])
        self.assertEqual(b.levels("buy"),((100,3),))
        with self.assertRaises(ValueError):
            b.apply(42,13,[])
        with self.assertRaises(RuntimeError):
            b.levels("buy")
        with self.assertRaises(RuntimeError):
            b.apply(42,12,[])
        b.initialize(42,20,[o])
        self.assertEqual(b.levels("buy"),((100,2),))
    def test_identity_and_wrap(self):
        b=SequencedBook(42)
        b.initialize(42,2**32-1,[])
        b.apply(42,0,[])
        with self.assertRaises(ValueError):
            b.apply(43,1,[])
        self.assertFalse(b.book.valid)
