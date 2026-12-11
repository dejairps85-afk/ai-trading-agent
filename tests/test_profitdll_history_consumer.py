import unittest
from futures_lab.profitdll_history_consumer import HistoricalRequest,paired_history
class HistoryTests(unittest.TestCase):
    def req(self,s="INDZ26"):
        r=HistoricalRequest(s,"2026-12-11")
        self.assertTrue(r.start(login=True,market=True,license_valid=True,return_code=0))
        return r
    def trade(self,r,n=1,sec=1,kind=2,price=100,qty=50):
        r.trade(symbol=r.symbol,exchange="F",stamp=f"11/12/2026 09:15:{sec:02d}.000",trade_number=n,price=price,quantity=qty,trade_type=kind)
    def done(self,r):
        r.update_progress(symbol=r.symbol,exchange="F",progress=100)
    def test_documented_types(self):
        r=self.req()
        for n,k in enumerate((2,3,4,13,32),1):self.trade(r,n,kind=k)
        self.done(r)
        self.assertEqual([e.side for e in r.events],["buy","sell","unknown","unknown","unknown"])
        self.assertTrue(r.report()["structurally_valid"])
    def test_invalid_code(self):
        r=self.req()
        with self.assertRaisesRegex(ValueError,"Unrecognized"):self.trade(r,kind=99)
        self.assertFalse(r.report()["structurally_valid"])
    def test_progress_required(self):
        r=self.req();self.trade(r)
        self.assertFalse(r.report()["structurally_valid"])
        self.done(r);self.assertTrue(r.report()["structurally_valid"])
        with self.assertRaises(ValueError):self.trade(r,n=2)
        self.assertFalse(r.report()["structurally_valid"])
    def test_reject_login(self):
        r=HistoricalRequest("INDZ26","2026-12-11")
        self.assertFalse(r.start(login=True,market=False,license_valid=True,return_code=0))
    def test_holdout(self):
        with self.assertRaisesRegex(ValueError,"Frozen holdout"):HistoricalRequest("INDZ26","2026-12-04")
    def test_pair(self):
        f=self.req();m=self.req("WINZ26")
        self.trade(f,qty=50);self.trade(m,qty=250)
        self.trade(m,2,6,32,105,1);self.trade(m,3,11,32,110,1)
        for r,n in ((f,2),(m,4)):
            self.trade(r,n,12,32,110,1);self.done(r)
        out=paired_history(f,m)
        self.assertEqual(out["groups"][0]["outcomes"],{"up":1})
        self.assertFalse(out["order_permission"])
        self.assertFalse(out["native_connection_verified"])
    def test_duplicate(self):
        r=self.req();self.trade(r)
        with self.assertRaisesRegex(ValueError,"duplicate"):self.trade(r)
        self.assertFalse(r.report()["structurally_valid"])
    def test_parameters(self):
        self.assertEqual(self.req().parameters(),("INDZ26","F","11/12/2026 09:15:00","11/12/2026 16:30:00"))
if __name__=="__main__":unittest.main()
