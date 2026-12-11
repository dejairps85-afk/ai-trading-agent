import tempfile,unittest,sqlite3,os
from pathlib import Path
from futures_lab.profitdll_local_archive_collect import collect_archive
from futures_lab.profitdll_history_consumer import HistoricalRequest
from futures_lab.profitdll_history_archive import save_request

def fake(stage,mode):
    if mode=="fail":return dict(structurally_valid=False,failure="synthetic_failure")
    r=HistoricalRequest("INDZ26","2026-12-11")
    r.start(login=True,market=True,license_valid=True,return_code=0)
    r.trade(symbol="INDZ26",exchange="F",stamp="11/12/2026 09:15:01.000",trade_number=1,price=100,quantity=50,trade_type=2)
    r.update_progress(symbol="INDZ26",exchange="F",progress=100)
    m=save_request(r,stage,dll_sha256="a"*64)
    if mode=="crash":os._exit(7)
    if mode=="corrupt":
        with sqlite3.connect(stage) as db:db.execute("DELETE FROM events")
    return dict(structurally_valid=True,records=m["records"],archive_digest=m["archive_digest"] if mode!="mismatch" else "0"*64)

class CollectTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.path=Path(tmp.name)/"history.sqlite"
    def collect(self,mode="ok",day="2026-12-11"):
        return collect_archive(self.path,symbol="INDZ26",day=day,sha="a"*64,max_events=100,worker=fake,args=(mode,),timeout=10)
    def test_publish(self):
        r=self.collect()
        self.assertTrue(r["archive_saved"])
        self.assertTrue(self.path.exists())
        self.assertEqual(r["records"],1)
        self.assertFalse(r["order_permission"])
        self.assertEqual(list(self.path.parent.iterdir()),[self.path])
    def test_failed(self):
        self.assertFalse(self.collect("fail")["archive_saved"])
        self.assertEqual(list(self.path.parent.iterdir()),[])
    def test_crash(self):
        self.assertFalse(self.collect("crash")["archive_saved"])
        self.assertFalse(self.path.exists())
    def test_corrupt(self):
        with self.assertRaisesRegex(ValueError,"digest"):self.collect("corrupt")
        self.assertFalse(self.path.exists())
    def test_mismatch(self):
        with self.assertRaisesRegex(ValueError,"manifest mismatch"):self.collect("mismatch")
        self.assertFalse(self.path.exists())
    def test_no_overwrite(self):
        self.path.write_bytes(b"preserve")
        with self.assertRaises(FileExistsError):self.collect()
        self.assertEqual(self.path.read_bytes(),b"preserve")
    def test_holdout(self):
        with self.assertRaisesRegex(ValueError,"Frozen holdout"):self.collect(day="2026-12-04")
        self.assertFalse(self.path.exists())
if __name__=="__main__":unittest.main()
