"""No live accounts, generated test records only."""
import json
from pathlib import Path
from types import SimpleNamespace as NS
from tempfile import TemporaryDirectory
import time
import unittest
from unittest.mock import patch
from performance import collect,read_performance,reconcile,write_new_snapshot,metrics,MAGIC,SERVER
from market import sample


class MockMT5:
    def __init__(self,rows):
        self.rows=rows;self.account=NS(login=7,server=SERVER,trade_mode=0,currency="BRL")
        self.active=[];self.calls=[]
    def account_info(self):return self.account
    def terminal_info(self):return NS(connected=True)
    def positions_get(self):return self.active
    def history_deals_get(self,*args,**kw):
        self.calls.append((args,kw))
        return [d for d in self.rows if "position" not in kw or d.position_id==kw["position"]]


def deal(ticket,pos,entry,kind,now,profit=0,charge=-.25,magic=MAGIC,volume=1,symbol="WDOF27"):
    return NS(ticket=ticket,position_id=pos,entry=entry,type=kind,time_msc=int(now*1000),
              profit=profit,commission=charge,swap=0,fee=0,magic=magic,volume=volume,symbol=symbol,price=5700+entry)


class PerformanceTest(unittest.TestCase):
    def setUp(self):
        self.now=time.time()-10000
        self.start=self.now-100
        self.end=self.now+100
        self.rows=[deal(1,1,0,0,self.now-10),deal(2,1,1,1,self.now,20),
                   deal(3,2,0,1,self.now+1),deal(4,2,1,0,self.now+2,-10)]
    def test_reconciled_snapshot(self):
        api=MockMT5(self.rows)
        snap=collect(api,7,self.start,self.end,0)
        self.assertEqual([c[1] for c in api.calls],[{},{"position":1},{"position":2}])
        with TemporaryDirectory() as d:
            p=Path(d)/"qfi-demo-test.json"
            write_new_snapshot(p,snap)
            before=p.read_bytes()
            f=read_performance(p);self.assertEqual(f["status"],"captured")
            m=f["metrics"];self.assertEqual(m["trades"],2)
            self.assertEqual(m["net"],9);self.assertEqual(m["drawdown_closed"],10.5)
            self.assertEqual(m["win_rate"],.5);self.assertAlmostEqual(m["profit_factor"],19.5/10.5)
            self.assertEqual(m["days"][0]["trades"],2)
            self.assertEqual(p.read_bytes(),before)
            with self.assertRaises(ValueError):write_new_snapshot(p,snap)
            p.write_bytes(before.replace(b'"net": 19.5',b'"net": 99.5'))
            self.assertEqual(read_performance(p)["status"],"invalid")
    def test_real_or_wrong_account_rejected_before_history(self):
        for mode,login in [(2,7),(0,8)]:
            api=MockMT5(self.rows);api.account.trade_mode=mode
            with self.assertRaisesRegex(ValueError,"identity"):collect(api,login,self.start,self.end,0)
            self.assertEqual(api.calls,[])
    def test_mixed_magic_and_open_excluded(self):
        self.rows[1].magic=0
        api=MockMT5(self.rows);api.active=[NS(identifier=2)]
        f=collect(api,7,self.start,self.end,0)
        self.assertEqual(f["trades"],[])
        self.assertEqual(f["excluded"],{"incomplete_or_mixed":1,"open_at_capture":1})
    def test_partial_closes_and_all_charges(self):
        rows=[deal(8,3,0,0,self.now-1,volume=2),deal(9,3,1,1,self.now,profit=10),deal(10,3,1,1,self.now+1,profit=20)]
        rows[2].fee=-.4;rows[2].swap=-.1
        r=reconcile(rows,3,0);self.assertEqual(r["volume"],2);self.assertEqual(r["net"],28.75)
        with self.assertRaises(ValueError):reconcile(rows[:-1],3,0)
    def test_missing_history_is_error(self):
        api=MockMT5(self.rows)
        with patch.object(api,"history_deals_get",return_value=None):
            with self.assertRaises(ValueError):collect(api,7,self.start,self.end,0)
    def test_no_loss_undefined_ratio(self):
        self.assertIsNone(metrics([])["win_rate"])
        self.assertIsNone(metrics([{"net":1,"closed":self.now}])["profit_factor"])


class MarketTest(unittest.TestCase):
    def test_overlap_preserve_same_ms_and_immutable(self):
        with TemporaryDirectory() as d:
            p=Path(d)/"ranges.jsonl"
            base=1797855000000
            def record(receipt,ticks):
                return {"received":receipt,"start":base//1000,"end":base//1000+100,
                        "symbol":"WDOF27","rows":[{"time_msc":base+t,"last":px,"volume_real":v,"flags":flags} for t,px,v,flags in ticks]}
            rows=[record(1,[(0,5700,1,56),(0,5700,1,56)]),record(2,[(0,5700,1,56),(0,5700,1,56),(70000,5704,2,88),(71000,5702,1,24)])]
            p.write_text("\n".join(json.dumps(x) for x in rows)+"\n{")
            before=p.read_bytes()
            out=sample(p,["WDOF27"])["symbols"]["WDOF27"]
            self.assertEqual(out["ticks"],4)
            self.assertEqual(out["buy_observed"],2);self.assertEqual(out["sell_observed"],2)
            self.assertEqual(out["unknown_observed"],1);self.assertEqual(out["side_coverage"],.75)
            self.assertEqual(len(out["candles"]),2);self.assertEqual(len(out["renko"]),3)
            self.assertEqual(p.read_bytes(),before)
    def test_invalid_and_missing(self):
        self.assertIsNone(sample(None,["WINZ26"]))
        with TemporaryDirectory() as d:
            p=Path(d)/"ranges.jsonl";p.write_text("bad\n")
            self.assertEqual(sample(p,["WINZ26"])["status"],"invalid")


if __name__=="__main__":unittest.main()
