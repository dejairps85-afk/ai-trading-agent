from contextlib import closing
import sqlite3,tempfile,unittest
from pathlib import Path
from futures_lab.profitdll_history_archive import save_request,study_archives,read_into
from futures_lab.profitdll_history_consumer import HistoricalRequest
class HistoryArchiveTests(unittest.TestCase):
    def setUp(self):
        d=tempfile.TemporaryDirectory();self.addCleanup(d.cleanup)
        self.full=Path(d.name)/"full.sqlite";self.mini=Path(d.name)/"mini.sqlite"
    def req(self,symbol,complete=True):
        r=HistoricalRequest(symbol,"2026-12-11")
        r.start(login=True,market=True,license_valid=True,return_code=0)
        qty=50 if symbol=="INDZ26" else 250
        for n,sec,p,q,k in ((1,1,100,qty,2),(2,6,105,1,32),(3,11,110,1,3),(4,12,110,1,32)):
            r.trade(symbol=symbol,exchange="F",stamp=f"11/12/2026 09:15:{sec:02d}.000",trade_number=n,price=p,quantity=q,trade_type=k)
        if complete:r.update_progress(symbol=symbol,exchange="F",progress=100)
        return r
    def save(self):
        save_request(self.req("INDZ26"),self.full,dll_sha256="a"*64)
        save_request(self.req("WINZ26"),self.mini,dll_sha256="a"*64)
    def study(self):
        return study_archives(self.full,self.mini,full_symbol="INDZ26",mini_symbol="WINZ26",session_date="2026-12-11")
    def test_pair_roundtrip(self):
        self.save();r=self.study()
        self.assertEqual(r["groups"][0]["outcomes"],{"up":1})
        self.assertEqual(len(r["archives"]),2)
        self.assertFalse(r["training_approved"])
        self.assertFalse(r["order_permission"])
    def test_incomplete_rejected(self):
        with self.assertRaisesRegex(ValueError,"Completed"):save_request(self.req("INDZ26",False),self.full,dll_sha256="a"*64)
        self.assertFalse(self.full.exists())
    def test_no_overwrite(self):
        self.save();before=self.full.read_bytes()
        with self.assertRaises(FileExistsError):save_request(self.req("INDZ26"),self.full,dll_sha256="a"*64)
        self.assertEqual(self.full.read_bytes(),before)
    def test_corruption(self):
        self.save()
        with closing(sqlite3.connect(self.mini)) as db, db:db.execute("UPDATE events SET payload=replace(payload, '250', '251') WHERE seq=0")
        with self.assertRaisesRegex(ValueError,"digest"):self.study()
    def test_missing_row(self):
        self.save()
        with closing(sqlite3.connect(self.mini)) as db, db:db.execute("DELETE FROM events WHERE seq=3")
        with self.assertRaisesRegex(ValueError,"digest"):self.study()
    def test_holdout(self):
        with self.assertRaisesRegex(ValueError,"Frozen holdout"):read_into(self.full,symbol="INDZ26",session_date="2026-12-04",consumer=lambda e:None)
if __name__=="__main__":unittest.main()
