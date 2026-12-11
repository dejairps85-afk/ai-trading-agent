import tempfile
import unittest
from pathlib import Path
from decimal import Decimal
from futures_lab.nelogica_tick_export import audit_export

class NelogicaTickExportTests(unittest.TestCase):
    def run_rows(self,rows):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"export.csv"
            p.write_text("ticker;day;time;id;price;qty;aggr;unused\n"+"\n".join(rows)+"\n")
            return audit_export(p,columns=dict(symbol="ticker",date="day",time="time",trade_id="id",price="price",quantity="qty",aggressor="aggr"),symbol="WINZ26",session_date="2026-12-03",tick_size=Decimal("5"),side_map={"C":"buy","V":"sell"},date_format="%d/%m/%Y",time_format="%H:%M:%S.%f")
    def test_split_date_time_and_identity(self):
        r=self.run_rows(["WINZ26;03/12/2026;09:00:00.123;1;130000;250;C;x","WINZ26;03/12/2026;09:00:00.123;2;130005;50;V;y"])
        self.assertTrue(r["structurally_valid"])
        self.assertEqual(r["accepted_rows"],2)
        self.assertEqual(r["trade_quantities"],{"buy":250,"sell":50})
        self.assertNotEqual(r["sha256"],r["normalized_sha256"])
        self.assertFalse(r["training_approved"])
    def test_wrong_contract(self):
        r=self.run_rows(["WINFUT;03/12/2026;09:00:00.123;1;130000;250;C;x"])
        self.assertFalse(r["structurally_valid"])
    def test_unknown_aggression_rejected(self):
        r=self.run_rows(["WINZ26;03/12/2026;09:00:00.123;1;130000;250;X;x"])
        self.assertFalse(r["structurally_valid"])
    def test_wrong_date(self):
        r=self.run_rows(["WINZ26;04/12/2026;09:00:00.123;1;130000;250;C;x"])
        self.assertFalse(r["structurally_valid"])
