import unittest
from unittest.mock import patch
from futures_lab.umdf_capture_trades import capture_trades

class CaptureTradesTests(unittest.TestCase):
    def run_capture(self, **options):
        return capture_trades("capture","templates",trade_type="T",new_action="N",tick_sizes={},**options)

    @patch("futures_lab.umdf_capture_trades.audit_capture")
    def test_complete_catalog(self, audit):
        def simulate(*args,on_decoded,**kwargs):
            on_decoded(1,156,{"TotNoRelatedSym":1,"LastFragment":"Y","RelatedSym":[{"SecurityID":1,"Symbol":"WINZ26"}]})
            return {"failures":{},"template_compile_errors":{}}
        audit.side_effect=simulate
        result=self.run_capture()
        self.assertEqual(result["trades"],())
        self.assertFalse(result["training_approved"])

    @patch("futures_lab.umdf_capture_trades.audit_capture")
    def test_incomplete_catalog(self,audit):
        audit.return_value={"failures":{},"template_compile_errors":{}}
        with self.assertRaisesRegex(ValueError,"incomplete"):
            self.run_capture()

    def test_limit(self):
        with self.assertRaises(ValueError):
            self.run_capture(max_trades=0)

    @patch("futures_lab.umdf_capture_trades.audit_capture")
    def test_trade_and_duplicate(self,audit):
        from decimal import Decimal
        def simulate(*args,on_decoded,**kwargs):
            on_decoded(1,156,{"TotNoRelatedSym":1,"LastFragment":"Y","RelatedSym":[{"SecurityID":1,"Symbol":"WINZ26"}]})
            message={"MDEntries":[{"SecurityID":1,"MDEntryType":"T","MDUpdateAction":"N","MDEntryPx":Decimal("130000"),"MDEntrySize":2,"TradeID":7}]}
            on_decoded(2,158,message)
            on_decoded(3,158,message)
            return {"failures":{},"template_compile_errors":{}}
        audit.side_effect=simulate
        result=capture_trades("capture","templates",trade_type="T",new_action="N",tick_sizes={"WIN":Decimal("5")},max_trades=1)
        self.assertEqual(len(result["trades"]),1)
        self.assertEqual(result["trades"][0].ticks,26000)
        self.assertEqual(result["trades"][0].quantity,2)

    @patch("futures_lab.umdf_capture_trades.audit_capture")
    def test_failed_audit(self,audit):
        def simulate(*args,on_decoded,**kwargs):
            on_decoded(1,156,{"TotNoRelatedSym":1,"LastFragment":"Y","RelatedSym":[{"SecurityID":1,"Symbol":"WINZ26"}]})
            return {"failures":{"framing":1},"template_compile_errors":{}}
        audit.side_effect=simulate
        with self.assertRaisesRegex(ValueError,"incomplete"):
            self.run_capture()
