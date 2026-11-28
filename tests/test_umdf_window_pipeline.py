import unittest
from unittest.mock import patch
from decimal import Decimal
from futures_lab.umdf_trade_candidate import TradeCandidate
from futures_lab.umdf_window_pipeline import build_windows

class WindowPipelineTests(unittest.TestCase):
    def records(self):
        return [(5,TradeCandidate("WINZ26",1,Decimal("130000"),2,1,26000),"B")]
    def test_join(self):
        book=object()
        with patch("futures_lab.umdf_window_pipeline.close_window",return_value="window") as close:
            self.assertEqual(build_windows(self.records(),[(7,"WINZ26",1,book)],window_ns=10,max_book_age_ns=3),("window",))
            self.assertEqual(close.call_args.kwargs["book_asof_ns"],7)
    def test_future(self):
        with self.assertRaises(ValueError):
            build_windows(self.records(),[(10,"WINZ26",1,object())],window_ns=10,max_book_age_ns=3)
    def test_wrong_instrument(self):
        with self.assertRaises(ValueError):
            build_windows(self.records(),[(7,"WINZ26",2,object())],window_ns=10,max_book_age_ns=3)

    def test_snapshot_is_independent(self):
        book={"bid":100}
        def snapshots():
            yield 7,"WINZ26",1,book
            book["bid"]=200
        with patch("futures_lab.umdf_window_pipeline.close_window",return_value="window") as close:
            build_windows(self.records(),snapshots(),window_ns=10,max_book_age_ns=3)
            self.assertEqual(close.call_args.args[5]["bid"],100)
