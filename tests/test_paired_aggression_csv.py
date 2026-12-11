import tempfile,unittest
from pathlib import Path
from futures_lab.paired_aggression_csv import study_csv
class IntakeTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.full=Path(self.tmp.name)/"full.csv"
        self.mini=Path(self.tmp.name)/"mini.csv"
        self.cfg=dict(columns={k:k for k in ("symbol","trade_id","price","quantity","aggressor","date","time")},side_map={"C":"buy","V":"sell","?":"unknown"},delimiter=";",decimal=",",encoding="utf-8",timezone="America/Sao_Paulo",date_format="%Y-%m-%d",time_format="%H:%M:%S")
        self.head="symbol;trade_id;price;quantity;aggressor;date;time\n"
        self.full.write_text(self.head+"INDZ26;1;100;50;C;2026-12-11;09:15:01\nINDZ26;2;100;1;?;2026-12-11;09:15:12\n")
        self.mini.write_text(self.head+"WINZ26;1;100;250;C;2026-12-11;09:15:01\nWINZ26;2;105;1;?;2026-12-11;09:15:06\nWINZ26;3;110;1;?;2026-12-11;09:15:11\nWINZ26;4;110;1;?;2026-12-11;09:15:12\n")
    def run_study(self,**kw):
        args=dict(full_symbol="INDZ26",mini_symbol="WINZ26",session_date="2026-12-11",full_mapping=self.cfg,mini_mapping=self.cfg)
        args.update(kw)
        return study_csv(self.full,self.mini,**args)
    def test_pair(self):
        r=self.run_study()
        self.assertTrue(r["structurally_valid"])
        self.assertEqual(r["groups"][0]["outcomes"],{"up":1})
        self.assertEqual(len(r["source_sha256"]),2)
        self.assertFalse(r["side_source_verified"])
        self.assertFalse(r["order_permission"])
    def test_unmapped(self):
        self.full.write_text(self.full.read_text().replace(";C;",";X;"))
        with self.assertRaisesRegex(ValueError,"Unmapped aggressor"):self.run_study()
    def test_off_grid(self):
        self.full.write_text(self.full.read_text().replace(";100;",";101;"))
        with self.assertRaisesRegex(ValueError,"Off-grid"):self.run_study()
    def test_holdout(self):
        with self.assertRaisesRegex(ValueError,"Frozen holdout"):self.run_study(session_date="2026-12-04")
    def test_duplicate(self):
        self.full.write_text(self.full.read_text().replace("INDZ26;2;","INDZ26;1;"))
        with self.assertRaisesRegex(ValueError,"Duplicate"):self.run_study()
    def test_missing_columns(self):
        self.full.write_text(self.full.read_text().replace("aggressor;","other;"))
        with self.assertRaisesRegex(ValueError,"Missing or duplicate"):self.run_study()
    def test_same_source(self):
        with self.assertRaisesRegex(ValueError,"Separate source"):study_csv(self.full,self.full,full_symbol="INDZ26",mini_symbol="WINZ26",session_date="2026-12-11",full_mapping=self.cfg,mini_mapping=self.cfg)
if __name__=="__main__":unittest.main()
