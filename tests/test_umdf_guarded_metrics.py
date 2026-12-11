import unittest
from fractions import Fraction
from futures_lab.umdf_sequenced_book import SequencedBook
from futures_lab.umdf_order_book import Order

class GuardedMetricsTests(unittest.TestCase):
    def test_metrics_follow_updates_and_block_after_gap(self):
        b=SequencedBook(42)
        b.initialize(42,10,[Order(1,"buy",100,6),Order(2,"sell",101,2)])
        m=b.metrics()
        self.assertEqual(m.imbalance,Fraction(1,2))
        self.assertEqual(m.microprice_ticks,Fraction(403,4))
        b.apply(42,11,[("change",Order(2,"sell",101,6))])
        self.assertEqual(b.metrics().imbalance,0)
        with self.assertRaises(ValueError):
            b.apply(42,13,[])
        with self.assertRaises(RuntimeError):
            b.metrics()
        b.initialize(42,20,[Order(1,"buy",100,1)])
        with self.assertRaises(ValueError):
            b.metrics()
    def test_crossed_book_rejected(self):
        b=SequencedBook(42)
        b.initialize(42,1,[Order(1,"buy",101,1),Order(2,"sell",100,1)])
        with self.assertRaises(ValueError):
            b.metrics()
