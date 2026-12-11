from contextlib import closing
import tempfile,unittest,sqlite3
from pathlib import Path
from futures_lab.profitdll_history_catalog import catalog
from futures_lab.profitdll_history_consumer import HistoricalRequest
from futures_lab.profitdll_history_archive import save_request

class CatalogTests(unittest.TestCase):
    def setUp(self):
        d=tempfile.TemporaryDirectory();self.addCleanup(d.cleanup);self.root=Path(d.name)
    def entry(self,s,day="2026-12-11"):
        r=HistoricalRequest(s,day)
        r.start(login=True,market=True,license_valid=True,return_code=0)
        r.trade(symbol=s,exchange="F",stamp="11/12/2026 09:15:01.000",trade_number=1,price=100,quantity=50,trade_type=2)
        r.update_progress(symbol=s,exchange="F",progress=100)
        path=self.root/(s+".sqlite")
        save_request(r,path,dll_sha256="a"*64)
        return dict(symbol=s,session_date=day,path=str(path))
    def test_pair_and_unpaired(self):
        r=catalog([self.entry("INDZ26"),self.entry("WINZ26"),self.entry("DOLF27")])
        self.assertEqual(r["paired_count"],1)
        self.assertEqual(r["records"],3)
        self.assertEqual(r["unpaired"],[dict(symbol="DOLF27",session_date="2026-12-11")])
        self.assertFalse(r["training_approved"])
    def test_duplicates(self):
        a=self.entry("INDZ26");r=catalog([a,a])
        self.assertEqual(r["archive_count"],0)
        self.assertEqual(len(r["rejected"]),2)
    def test_maturity_separation(self):
        r=catalog([self.entry("INDZ26"),self.entry("WING27")])
        self.assertEqual(r["paired_count"],0)
        self.assertEqual(len(r["unpaired"]),2)
    def test_corruption(self):
        a=self.entry("INDZ26")
        with closing(sqlite3.connect(a["path"])) as db, db:db.execute("DELETE FROM events")
        r=catalog([a])
        self.assertEqual(r["archive_count"],0)
        self.assertEqual(len(r["rejected"]),1)
    def test_holdout_preflight(self):
        with self.assertRaisesRegex(ValueError,"Frozen holdout"):
            catalog([dict(symbol="WINZ26",session_date="2026-12-04",path="missing.sqlite")])
    def test_missing(self):
        r=catalog([dict(symbol="WINZ26",session_date="2026-12-11",path=str(self.root/"missing.sqlite"))])
        self.assertEqual(len(r["rejected"]),1)
    def test_alias_duplicate(self):
        a=self.entry("INDZ26");b=dict(a,symbol="WINZ26")
        r=catalog([a,b])
        self.assertEqual(r["archive_count"],0)
if __name__=="__main__":unittest.main()
