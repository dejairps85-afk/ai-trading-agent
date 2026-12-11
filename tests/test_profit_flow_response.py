import unittest
from datetime import date, datetime, timedelta
from decimal import Decimal
from futures_lab.profit_flow_response import measure_synthetic_flow_response


class FlowResponseTests(unittest.TestCase):
    day=date(2026,12,10)
    start=datetime(2026,12,10,9)

    def flow(self, directions=((1,1),(-1,0),(0,0))):
        return {"synthetic":True,"training_approved":False,"live_approved":False,
                "order_permission":False,"full_symbol":"INDZ26","mini_symbol":"WINZ26",
                "session_date":self.day,"seconds":10,"latency_seconds":1,
                "rows":[{"start_local":self.start+timedelta(seconds=i*10),
                         "bucket_closed_local":self.start+timedelta(seconds=i*10+10),
                         "decision_not_before_local":self.start+timedelta(seconds=i*10+11),
                         "mini_only_direction":a,"full_confirmed_direction":b}
                        for i,(a,b) in enumerate(directions)]}

    def trade(self, sec, price, qty=1, label="Buyer"):
        return {"symbol":"WINZ26","session_date":self.day,
                "timestamp_local":self.start+timedelta(seconds=sec),
                "price":Decimal(price),"quantity":qty,"label":label}

    def run_case(self,trades,flow=None,**kw):
        return measure_synthetic_flow_response(flow or self.flow(),trades,synthetic=True,**kw)

    def test_weighted_reference_and_direction(self):
        trades=[self.trade(11,100,1),self.trade(11,110,3),self.trade(16,115),
                self.trade(21,120),self.trade(26,110)]
        r=self.run_case(trades)
        self.assertEqual(r["rows"][0]["reference_vwap"],Decimal("107.5"))
        self.assertEqual(r["rows"][0]["responses"][5]["signed_move_ticks"],Decimal("1.5"))
        self.assertEqual(r["rows"][1]["responses"][5]["signed_move_ticks"],2)
        s=r["summary"][5]
        self.assertEqual(s["mini_only"]["mean_signed_ticks"],Decimal("1.75"))
        self.assertEqual(s["full_confirmed"]["observed"],1)
        self.assertEqual(s["not_confirmed"]["observed"],1)
        self.assertFalse(r["execution_pnl_available"])

    def test_missing_endpoint_no_nearest_or_fill(self):
        r=self.run_case([self.trade(10,100),self.trade(16,120),self.trade(22,100)])
        self.assertEqual(r["summary"][5]["mini_only"]["missing"],2)
        self.assertIsNone(r["summary"][5]["mini_only"]["mean_signed_ticks"])

    def test_other_labels_excluded(self):
        r=self.run_case([self.trade(11,100),self.trade(11,200,100,"Auction"),
                         self.trade(16,105),self.trade(16,500,100,"RLP")])
        self.assertEqual(r["rows"][0]["responses"][5]["signed_move_ticks"],1)

    def test_trade_order_and_duplicates_preserved(self):
        a=[self.trade(11,100),self.trade(11,110),self.trade(11,110),self.trade(16,115)]
        self.assertEqual(self.run_case(a),self.run_case(reversed(a)))
        self.assertNotEqual(self.run_case(a)["rows"][0]["reference_vwap"],
                            self.run_case(a[1:])["rows"][0]["reference_vwap"])

    def test_future_prices_do_not_change_prior_reference(self):
        a=[self.trade(11,100),self.trade(16,105)]
        b=a+[self.trade(71,200)]
        x,y=self.run_case(a),self.run_case(b)
        self.assertEqual(x["rows"][0]["reference_vwap"],y["rows"][0]["reference_vwap"])
        self.assertEqual(x["rows"][0]["responses"][5],y["rows"][0]["responses"][5])

    def test_invalid_clock_and_subset(self):
        f=self.flow()
        f["rows"][0]["decision_not_before_local"]-=timedelta(seconds=1)
        with self.assertRaises(ValueError):
            self.run_case([],f)
        with self.assertRaises(ValueError):
            self.run_case([],self.flow(((1,-1),)))

    def test_invalid_trade_and_real_rejected(self):
        with self.assertRaises(ValueError):
            self.run_case([self.trade(11,101)])
        with self.assertRaises(ValueError):
            measure_synthetic_flow_response(self.flow(),[],synthetic=False)

    def test_zero_candidates(self):
        r=self.run_case([],self.flow(((0,0),)))
        self.assertEqual(r["summary"][10]["mini_only"]["candidates"],0)
        self.assertIsNone(r["summary"][10]["mini_only"]["coverage"])


if __name__=="__main__":
    unittest.main()
