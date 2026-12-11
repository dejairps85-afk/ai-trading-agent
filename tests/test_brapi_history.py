import unittest
from futures_lab.brapi_history import parse_history,history_url

class BrapiTests(unittest.TestCase):
    def fixture(self):
        return {"future":{"symbol":"WINM26","underlyingAsset":"WIN",
            "history":[{"date":1779235200,"open":None,"high":179945,"low":176180,
            "close":178650,"settlement":179115,"trades":4906603,"volume":17533842}]}}
    def test_documented_shape(self):
        r=parse_history(self.fixture(),symbol="WINM26")
        self.assertIsNone(r["records"][0]["open"])
        self.assertEqual(r["records"][0]["settlement"],179115)
        self.assertFalse(r["training_approved"])
    def test_invalid(self):
        with self.assertRaises(ValueError):
            history_url("WIN&token=secret")
        p=self.fixture()
        p["future"]["history"][0]["close"]=1
        with self.assertRaises(ValueError):
            parse_history(p,symbol="WINM26")
    def test_duplicate(self):
        p=self.fixture()
        p["future"]["history"]*=2
        with self.assertRaises(ValueError):
            parse_history(p,symbol="WINM26")
