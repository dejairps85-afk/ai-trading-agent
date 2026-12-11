import unittest
from unittest.mock import patch
from tempfile import TemporaryDirectory
from futures_lab.brapi_collect import collect_history

class CollectTests(unittest.TestCase):
    @patch("futures_lab.brapi_collect.fetch_history")
    def test_collection(self,fetch):
        def response(symbol,**kwargs):
            return dict(report=dict(symbol=symbol,records=[{"close":100}],training_approved=False),
                        retrieved_at="2026-11-29T00:00:00+00:00",training_approved=False)
        fetch.side_effect=response
        with TemporaryDirectory() as d:
            result=collect_history(["WINZ26","WDOZ26"],d)
            self.assertEqual(len(result["completed"]),2)
            self.assertFalse(result["training_approved"])
            self.assertEqual(fetch.call_count,2)
    @patch("futures_lab.brapi_collect.fetch_history")
    def test_prevalidate(self,fetch):
        for symbols in (["WINZ26","invalid"],["WINZ26","WINZ26"],[],["WINZ26"]*13):
            with self.assertRaises(ValueError):
                collect_history(symbols,"unused")
        fetch.assert_not_called()
