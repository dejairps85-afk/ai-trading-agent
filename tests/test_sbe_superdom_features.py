import unittest
from futures_lab.sbe_superdom_features import features
from futures_lab.umdf_order_book import Order


class SbeSuperdomTests(unittest.TestCase):
    def setUp(self):
        self.before=[Order(1,"buy",100,60),Order(2,"sell",101,80)]
        self.after=[Order(1,"buy",100,110),Order(2,"sell",101,70)]

    def test_features(self):
        out=features(self.before,self.after,endpoint_match=True)
        self.assertEqual(out["imbalance"],"2/9")
        self.assertEqual(out["endpoint_ofi_proxy"],(60,None,None,None,None))
        self.assertEqual(out["bid_large_level"]["quantity"],110)
        self.assertIsNone(out["ask_large_level"])
        self.assertFalse(out["training_approved"])

    def test_reject_unreconciled(self):
        with self.assertRaises(ValueError):
            features(self.before,self.after,endpoint_match=False)

    def test_reject_crossed_and_duplicate(self):
        for bad in ([Order(1,"buy",101,10),Order(2,"sell",101,10)],self.after+[self.after[0]]):
            with self.assertRaises(ValueError):
                features(self.before,bad,endpoint_match=True)
