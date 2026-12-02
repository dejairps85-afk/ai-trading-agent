import unittest
from scripts.order_flow_feature_contract import features

class OrderFlowContractTest(unittest.TestCase):
    def test_signed_flow(self):
        a=dict(symbol="WINJ25",event_index=1,price=100,quantity=3,bid=95,ask=100,bid_quantity=6,ask_quantity=2,aggressor="buy")
        b=dict(a,event_index=2,quantity=1,aggressor="sell")
        result=features([a,b],aggressor_verified=True,book_verified=True)
        self.assertEqual(result["delta"],2)
        self.assertEqual(result["normalized_delta"],0.5)
        self.assertEqual(result["mean_book_imbalance"],0.5)
        with self.assertRaises(ValueError):
            features([a,b],aggressor_verified=False,book_verified=True)
        with self.assertRaises(ValueError):
            features([b,a],aggressor_verified=True,book_verified=True)
        with self.assertRaises(ValueError):
            features([a,dict(b,aggressor="unknown")],aggressor_verified=True,book_verified=True)
