import json
import tempfile
import unittest
from pathlib import Path
from contextlib import redirect_stdout,redirect_stderr
from io import StringIO
from scripts.audit_nelogica_ticks import main

class AuditNelogicaCliTests(unittest.TestCase):
    def setup_files(self,d):
        root=Path(d)
        csv=root/"ticks.csv"
        csv.write_text("ticker;day;time;id;price;qty;aggr\nWINZ26;03/12/2026;09:00:00.123;1;130000;250;C\n")
        mapping=root/"mapping.json"
        mapping.write_text(json.dumps(dict(columns=dict(symbol="ticker",date="day",time="time",trade_id="id",price="price",quantity="qty",aggressor="aggr"),symbol="WINZ26",session_date="2026-12-03",tick_size="5",side_map={"C":"buy","V":"sell"},date_format="%d/%m/%Y",time_format="%H:%M:%S.%f")))
        return csv,mapping,root/"report.json"
    def test_local_report(self):
        with tempfile.TemporaryDirectory() as d:
            csv,mapping,report=self.setup_files(d)
            with redirect_stdout(StringIO()):self.assertEqual(main(list(map(str,(csv,mapping,report)))),0)
            r=json.loads(report.read_text())
            self.assertEqual(r["accepted_rows"],1)
            self.assertFalse(r["training_approved"])
    def test_no_overwrite(self):
        with tempfile.TemporaryDirectory() as d:
            csv,mapping,report=self.setup_files(d)
            report.write_text("existing")
            with redirect_stderr(StringIO()),self.assertRaises(SystemExit):main(list(map(str,(csv,mapping,report))))
            self.assertEqual(report.read_text(),"existing")
    def test_invalid_rows_reported(self):
        with tempfile.TemporaryDirectory() as d:
            csv,mapping,report=self.setup_files(d)
            csv.write_text(csv.read_text().replace("130000","130001"))
            with redirect_stdout(StringIO()):self.assertEqual(main(list(map(str,(csv,mapping,report)))),2)
            self.assertFalse(json.loads(report.read_text())["structurally_valid"])
