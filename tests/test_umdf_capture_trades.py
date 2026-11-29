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
