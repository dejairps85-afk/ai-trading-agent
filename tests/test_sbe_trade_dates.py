import unittest
from futures_lab.sbe_trade_dates import decode_local_market_date, decode_transaction_day, summarize_trade_dates


class SBETradeDateTests(unittest.TestCase):
    def test_b3_reference(self):
        self.assertEqual(decode_local_market_date(18319), "2020-02-27")
        self.assertEqual(decode_local_market_date(0), "1970-01-01")

    def test_bad_values(self):
        for value in (True, -1, 65535, 65536, "18319", 18319.0):
            with self.subTest(value=value), self.assertRaises(ValueError):
                decode_local_market_date(value)

    def test_local_day_boundary(self):
        self.assertEqual(decode_transaction_day(0), "1969-12-31")
        self.assertEqual(decode_transaction_day(3*3600*10**9), "1970-01-01")

    def test_distinguish_trades_from_statistics(self):
        result = summarize_trade_dates({"53:18319": 10, "56:18319": 3, "53:65535": 1})
        self.assertEqual(result["decoded_message_counts"], {"53":{"2020-02-27":10}, "56":{"2020-02-27":3}})
        self.assertEqual(result["rejected"], {"53:65535":1})
        self.assertFalse(result["exchange_session_verified"])
        self.assertFalse(result["training_approved"])
        self.assertFalse(result["live_approved"])


if __name__ == "__main__":
    unittest.main()
