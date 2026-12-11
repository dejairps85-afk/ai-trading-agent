import unittest
from decimal import Decimal
from futures_lab.umdf_order_book import OrderBook,Order
from futures_lab.umdf_candidate_replay import replay_book

class CandidateReplayTest(unittest.TestCase):
    def test_replay(self):
        book=OrderBook()
        book.initialize([Order("a","buy",20,2)])
        entry=dict(SecurityID=1,MDEntryType="0",MDUpdateAction=1,OrderID="a",MDEntryPx=Decimal("100"),MDEntrySize=4)
        msg=dict(SendingTime=20261015120000000,MDEntries=[entry])
        rows=list(replay_book(book,1,"WINV26",10,[(11,None),(12,msg)],"20261015"))
        self.assertEqual(rows[-1]["updates"],1)
        self.assertEqual(book.levels("buy"),((20,4),))
        with self.assertRaises(ValueError):
            list(replay_book(book,1,"WINV26",12,[(14,None)],"20261015"))
        self.assertFalse(book.valid)

    def test_timestamp_regression_and_clear(self):
        for messages in ([dict(SendingTime=20261015120000001),dict(SendingTime=20261015120000000)], [dict(SendingTime=20261015120000000,MDEntries=[dict(SecurityID=1,MDEntryType="J")])]):
            book=OrderBook()
            book.initialize([Order("a","buy",20,2)])
            with self.assertRaises(ValueError):
                list(replay_book(book,1,"WINV26",10,enumerate(messages,11),"20261015"))
            self.assertFalse(book.valid)
