import unittest
from decimal import Decimal
from futures_lab.sbe_normalize import normalize, signed64


class NormalizeTests(unittest.TestCase):
    def base(self):
        return dict(template_id=50, security_id=123, price_raw=1267450000,
                    quantity_raw=7, report_sequence=1, transaction_time_ns=123,
                    entry_type=48, order_id=88, update_action=0,
                    previous_quantity_raw=1<<63)

    def test_order_scale_and_null(self):
        out=normalize(self.base(),tick_size=Decimal("5"))
        self.assertEqual(out["price"],Decimal("126745"))
        self.assertEqual(out["ticks"],25349)
        self.assertEqual(out["side"],"buy")
        self.assertEqual(out["action"],"add")
        self.assertIsNone(out["previous_quantity"])
        self.assertFalse(out["training_approved"])

    def test_signed_and_mandatory_null(self):
        self.assertEqual(signed64((1<<64)-1),-1)
        self.assertIsNone(signed64(1<<63,optional=True))
        with self.assertRaises(ValueError):
            signed64(1<<63)

    def test_reject_invalid_grid_and_unknown_actions(self):
        for changes in ({"price_raw":1267450001},{"update_action":3},{"entry_type":50},
                        {"quantity_raw":(1<<64)-1}):
            with self.subTest(changes=changes),self.assertRaises(ValueError):
                normalize(dict(self.base(),**changes),tick_size=Decimal("5"))

    def test_summary_aggressor_is_not_trade(self):
        base=dict(template_id=55,security_id=123,price_raw=1267450000,quantity_raw=4,
                  report_sequence=5,transaction_time_ns=123,aggressor_side=2,
                  hidden_quantity_raw=1<<63,cancel_quantity_raw=0)
        out=normalize(base,tick_size=Decimal("5"))
        self.assertEqual(out["aggressor_side"],"sell")
        self.assertEqual(out["action"],"execution_summary")
        self.assertFalse(out["book_continuity_verified"])
        self.assertFalse(out["live_approved"])
