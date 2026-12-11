import unittest
from datetime import date
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from futures_lab.profit_flow_study import run_synthetic_profit_study, summarize_synthetic_sessions


class ProfitFlowStudyTests(unittest.TestCase):
    days=(date(2026,12,9),date(2026,12,10),date(2026,12,11))

    def report(self,day,n,a,b):
        def group(k,v):
            return {"candidates":k,"observed":k if v is not None else 0,
                    "missing":0 if v is not None else k,"mean_signed_ticks":v}
        x,y=Decimal(a),Decimal(b) if b is not None else None
        g=group(n,x)
        j=group(n,y)
        both={"candidates":2*n,"observed":g["observed"]+j["observed"],
              "missing":g["missing"]+j["missing"],
              "mean_signed_ticks":(x+y)/2 if y is not None else x}
        return {"synthetic":True,"session_date":day,"symbol":"WINZ26",
                "full_symbol":"INDZ26","seconds":10,"latency_seconds":1,
                "mini_threshold":Decimal(".2"),"horizons":(10,),
                "training_approved":False,"promotion_approved":False,
                "order_permission":False,"execution_pnl_available":False,
                "summary":{10:{"mini_only":both,"full_confirmed":g,"not_confirmed":j}}}

    def reports(self):
        return [self.report(self.days[0],100,4,0),
                self.report(self.days[1],1,0,2),
                self.report(self.days[2],3,2,None)]

    def test_equal_day_weight_not_signal_weight(self):
        r=summarize_synthetic_sessions(self.days,self.reports(),synthetic=True)["summary"][10]
        c=r["confirmed_vs_unconfirmed"]
        self.assertEqual(c["equal_session_mean_difference_ticks"],Decimal(1))
        self.assertEqual((c["paired_sessions"],c["unpaired_sessions"]), (2,1))
        self.assertEqual((c["positive_sessions"],c["negative_sessions"]), (1,1))

    def test_missing_endpoints_retained(self):
        r=summarize_synthetic_sessions(self.days,self.reports(),synthetic=True)["summary"][10]
        self.assertEqual(r["not_confirmed"]["missing"],3)
        self.assertEqual(r["mini_only"]["candidates"],208)
        self.assertEqual(r["confirmed_vs_all"]["paired_sessions"],3)

    def test_mixed_settings_or_missing_day_rejected(self):
        r=self.reports()
        with self.assertRaises(ValueError):
            summarize_synthetic_sessions(self.days,r[:-1],synthetic=True)
        r[1]["latency_seconds"]=2
        with self.assertRaises(ValueError):
            summarize_synthetic_sessions(self.days,r,synthetic=True)

    def test_inconsistent_totals_rejected(self):
        r=self.reports()
        r[0]["summary"][10]["mini_only"]["observed"]-=1
        with self.assertRaises(ValueError):
            summarize_synthetic_sessions(self.days,r,synthetic=True)

    def test_real_rejected(self):
        with self.assertRaises(ValueError):
            summarize_synthetic_sessions(self.days,self.reports(),synthetic=False)
        with self.assertRaises(ValueError):
            run_synthetic_profit_study("a","b",synthetic=False)

    def test_manifest_pinned_and_price_scan_requested(self):
        f={"symbol":"INDZ26","session_date":"2026-12-10","artifact_sha256":{"trades.parquet":"f"}}
        m={"symbol":"WINZ26","session_date":"2026-12-10","artifact_sha256":{"trades.parquet":"m"}}
        with patch("futures_lab.profit_flow_study._manifest",side_effect=[f,m,f,m]), \
             patch("futures_lab.profit_flow_study._trades",return_value=[]) as scan:
            r=run_synthetic_profit_study("f","m",synthetic=True)
            self.assertEqual(r["source_artifact_sha256"],{"INDZ26":"f","WINZ26":"m"})
            scan.assert_called_with(Path("m"),m,include_price=True)

    def test_csv_parquet_response(self):
        try:
            import pyarrow
        except ImportError:
            self.skipTest("pyarrow not installed")
        from futures_lab.profit_trade_parquet import convert,sha256
        with TemporaryDirectory() as root:
            root=Path(root)
            for symbol,events in (("INDZ26",[(2,165000,100)]),
                                  ("WINZ26",[(21,165050,1),(11,165000,1),(2,165000,250)])):
                src=root/(symbol+".csv")
                src.write_text("".join(f"{symbol};12/10/2026;09:00:{t:02d};A;{p};{q};B;Buyer\n"
                                       for t,p,q in events),encoding="cp1252")
                convert(src,root/"out",symbol=symbol,session_date="2026-12-10",
                        expected_sha256=sha256(src),synthetic=True)
            r=run_synthetic_profit_study(root/"out/INDZ26_2026-12-10",
                                         root/"out/WINZ26_2026-12-10",synthetic=True)
            self.assertEqual(r["summary"][10]["full_confirmed"]["mean_signed_ticks"],10)
            self.assertFalse(r["execution_pnl_available"])


if __name__=="__main__":
    unittest.main()
