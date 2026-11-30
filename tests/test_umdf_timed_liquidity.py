import unittest
from futures_lab.umdf_order_book import Order
from futures_lab.umdf_sequenced_book import SequencedBook
from futures_lab.umdf_timed_liquidity import timed_liquidity_context

class TimedLiquidityTests(unittest.TestCase):
    def test_bounds_and_freshness(self):
        book=SequencedBook(10)
        book.initialize(10,1,[Order("A","buy",100,5),Order("B","sell",101,5)])
        a=book.apply(10,2,[])
        b=book.apply(10,3,[])
        def run(rows):
            return timed_liquidity_context(rows,book,start_ns=100,end_ns=200,max_book_age_ns=20)
        result=run([(100,a),(180,b)])
        self.assertEqual(result["book_asof_ns"],180)
        self.assertFalse(result["timestamp_source_verified"])
        self.assertFalse(result["training_approved"])
        for rows in ([],[(99,a),(180,b)],[(100,a),(200,b)],
                     [(100,a),(179,b)],[(190,a),(180,b)],[(180,a)]):
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                run(rows)
