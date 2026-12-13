import unittest
from qf017_intraday_activity import bucket, pnl

class IntradayTests(unittest.TestCase):
    def test_boundaries(self):
        self.assertIsNone(bucket(539))
        self.assertEqual(bucket(540),(540,555))
        self.assertEqual(bucket(555),(555,600))
        self.assertEqual(bucket(839),(780,840))
        self.assertEqual(bucket(840),(840,900))
        self.assertIsNone(bucket(1030))

    def test_entry_hour_and_cost(self):
        t=[{"id":"a","side":1,"quantity":1,"entry_time":"09:59:00","exit_time":"10:01:00","entry_price":100000,"exit_price":100050},
           {"id":"b","side":-1,"quantity":1,"entry_time":"14:00:00","exit_time":"14:01:00","entry_price":100000,"exit_price":100025}]
        r=pnl(t,"WIN")
        self.assertEqual(r["09:15-10:00"]["net_brl"],"9.49")
        self.assertEqual(r["14:00-15:00"]["net_brl"],"-5.51")

    def test_wdo_cost(self):
        t=[{"id":"a","side":1,"quantity":1,"entry_time":"10:00:00","exit_time":"10:01:00","entry_price":"5000.0","exit_price":"5001.0"}]
        self.assertEqual(pnl(t,"WDO")["10:00-11:00"]["net_brl"],"7.60")
        with self.assertRaises(ValueError): pnl(t+t,"WDO")

if __name__=="__main__":
    unittest.main()
