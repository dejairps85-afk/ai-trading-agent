import unittest
from datetime import date, datetime, timedelta
from decimal import Decimal
from unittest.mock import patch

from futures_lab.profit_flow_pair import _align
from futures_lab.profit_flow_bridge import build_synthetic_profit_flow, _decision_rows


class ProfitFlowBridgeTests(unittest.TestCase):
    day = date(2026,12,10)
    start = datetime(2026,12,10,9)

    def event(self, symbol, sec, qty, label):
        return {"symbol":symbol,"session_date":self.day,
                "timestamp_local":self.start+timedelta(seconds=sec),
                "quantity":qty,"label":label}

    def pair(self, full, mini):
        return {"synthetic":True,"full_symbol":"INDZ26","mini_symbol":"WINZ26",
                "session_date":self.day,"seconds":10,"training_approved":False,
                "live_approved":False,"order_permission":False,
                "rows":_align(full,mini,full="INDZ26",mini="WINZ26",day=self.day,seconds=10)}

    def bridge(self, full, mini, **kw):
        with patch("futures_lab.profit_flow_bridge.analyze_synthetic_pair",
                   return_value=self.pair(full,mini)) as analyzer:
            r = build_synthetic_profit_flow("full","mini",**kw)
            analyzer.assert_called_once_with("full","mini",seconds=10)
            return r

    def test_confirmation_and_lots(self):
        f=[self.event("INDZ26",1,100,"Buyer")]
        m=[self.event("WINZ26",2,250,"Buyer")]
        r=self.bridge(f,m)
        b=r["rows"][0]
        self.assertEqual((b["mini_only_direction"],b["full_confirmed_direction"]),(1,1))
        self.assertEqual(b["full"]["large_count"]["100"]["Buyer"],1)
        self.assertEqual(b["mini"]["large_count"]["250"]["Buyer"],1)
        self.assertEqual(r["confirmation_coverage"],Decimal(1))
        self.assertFalse(r["order_permission"])

    def test_conflict_and_missing_not_forward_filled(self):
        f=[self.event("INDZ26",1,100,"Seller")]
        m=[self.event("WINZ26",2,250,"Buyer"),self.event("WINZ26",12,250,"Buyer")]
        r=self.bridge(f,m)
        self.assertEqual([b["full_confirmed_direction"] for b in r["rows"]],[0,0])
        self.assertTrue(r["rows"][0]["direction_conflict"])
        self.assertIsNone(r["rows"][1]["full"])
        self.assertEqual(r["rows"][1]["reason"],"missing_full_signed_flow")
        self.assertEqual(r["confirmation_coverage"],0)

    def test_other_labels_not_signed(self):
        f=[self.event("INDZ26",1,1000,"RLP")]
        m=[self.event("WINZ26",2,250,"Buyer"),self.event("WINZ26",3,900,"Auction")]
        b=self.bridge(f,m)["rows"][0]
        self.assertIsNone(b["full"]["imbalance"])
        self.assertEqual(b["mini"]["imbalance"],1)
        self.assertEqual(b["mini"]["auction_volume"],900)
        self.assertEqual(b["full_confirmed_direction"],0)

    def test_latency_and_future_prefix(self):
        f=[self.event("INDZ26",1,100,"Buyer")]
        m=[self.event("WINZ26",2,250,"Buyer")]
        a=self.bridge(f,m,latency_seconds=2)
        b=self.bridge(f+[self.event("INDZ26",10,100,"Seller")],m,latency_seconds=2)
        self.assertEqual(a["rows"][0],b["rows"][0])
        self.assertEqual(a["rows"][0]["decision_not_before_local"],self.start+timedelta(seconds=12))

    def test_threshold_exact_and_short(self):
        f=[self.event("INDZ26",1,100,"Seller")]
        m=[self.event("WINZ26",2,40,"Buyer"),self.event("WINZ26",3,60,"Seller")]
        b=self.bridge(f,m)["rows"][0]
        self.assertEqual(b["mini"]["imbalance"],Decimal("-.2"))
        self.assertEqual(b["full_confirmed_direction"],-1)

    def test_no_eligible_and_empty(self):
        r=self.bridge([],[])
        self.assertEqual(r["observed_union_bins"],0)
        self.assertIsNone(r["confirmation_coverage"])

    def test_invalid_parameters_and_real_flag(self):
        for kw in ({"latency_seconds":0},{"latency_seconds":True},{"mini_threshold":Decimal("NaN")}):
            with self.subTest(kw=kw),self.assertRaises(ValueError):
                self.bridge([],[],**kw)
        pair=self.pair([],[])
        pair["synthetic"]=False
        with self.assertRaises(ValueError):
            _decision_rows(pair,latency_seconds=1,mini_threshold=Decimal(".2"))

    def test_csv_parquet_pair_end_to_end(self):
        import tempfile
        from pathlib import Path
        from futures_lab.profit_trade_parquet import convert, sha256
        try:
            import pyarrow
        except ImportError:
            self.skipTest("pyarrow not installed")
        with tempfile.TemporaryDirectory() as root:
            root = Path(root)
            for symbol, qty, price in (("DOLF27",100,"5400"),("WDOF27",250,"5400")):
                src = root / (symbol+".csv")
                src.write_text(f"{symbol};12/10/2026;09:00:02;A;{price};{qty};B;Buyer\n",
                               encoding="cp1252")
                convert(src,root/"out",symbol=symbol,session_date="2026-12-10",
                        expected_sha256=sha256(src),synthetic=True)
            r = build_synthetic_profit_flow(root/"out/DOLF27_2026-12-10",
                                            root/"out/WDOF27_2026-12-10")
            self.assertEqual(r["full_symbol"],"DOLF27")
            self.assertEqual(r["full_confirmed_bins"],1)
            self.assertEqual(r["rows"][0]["decision_not_before_local"],
                             self.start+timedelta(seconds=11))
            self.assertFalse(r["training_approved"])


if __name__=="__main__":
    unittest.main()
