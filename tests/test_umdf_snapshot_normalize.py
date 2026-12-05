import unittest
from decimal import Decimal
from futures_lab.umdf_snapshot_normalize import snapshot_book

class SnapshotNormalizeTest(unittest.TestCase):
    def test_snapshot(self):
        e=dict(MDEntryType="0",MDEntryDate=20261015,OrderID="a",MDEntryPx=Decimal("100"),MDEntrySize=2)
        m=dict(SecurityID=1,SendingTime=20261015120000000,LastMsgSeqNumProcessed=10,MDEntries=[e])
        _,_,seq,book=snapshot_book(m,{"1":"WINV26"},"20261015")
        self.assertEqual(seq,10)
        self.assertEqual(book.levels("buy"),((20,2),))
        with self.assertRaises(ValueError):
            snapshot_book(m,{"1":"WINV26"},"20261014")
        with self.assertRaises(ValueError):
            snapshot_book({**m,"MDEntries":[e,e]},{"1":"WINV26"},"20261015")
