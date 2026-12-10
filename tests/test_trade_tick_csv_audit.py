import tempfile
import unittest
from pathlib import Path
from decimal import Decimal
from futures_lab.trade_tick_csv_audit import audit

class TradeTickCsvAuditTests(unittest.TestCase):
    def run_rows(self,rows):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"sample.csv"
            p.write_text("time;symbol;id;price;qty;side\n"+"\n".join(rows)+"\n")
            return audit(p,columns=dict(timestamp="time",symbol="symbol",trade_id="id",price="price",quantity="qty",aggressor="side"),symbol="WINZ26",session_date="2026-12-03",tick_size=Decimal("5"),side_map={"C":"buy","V":"sell","N":"unknown"},timestamp_format="%Y-%m-%d %H:%M:%S.%f")
    def row(self,ident,qty=250,side="C",day="2026-12-03",price="130000"):
        return f"{day} 09:00:00.123;WINZ26;{ident};{price};{qty};{side}"
    def test_same_time_distinct_ids(self):
        r=self.run_rows([self.row("1"),self.row("2",500,"V")])
        self.assertTrue(r["structurally_valid"])
        self.assertEqual(r["large_trade_counts"]["250:buy"],1)
        self.assertEqual(r["large_trade_counts"]["500:sell"],1)
        self.assertFalse(r["training_approved"])
    def test_duplicate_id(self):
        r=self.run_rows([self.row("1"),self.row("1")])
        self.assertFalse(r["structurally_valid"])
        self.assertEqual(r["accepted_rows"],1)
    def test_date_grid_and_quantity(self):
        r=self.run_rows([self.row("1",day="2026-12-04"),self.row("2",price="130001"),self.row("3",qty="1,5")])
        self.assertFalse(r["structurally_valid"])
        self.assertEqual(r["accepted_rows"],0)
    def test_unknown_is_not_zero_or_buy_sell(self):
        r=self.run_rows([self.row("1",100,"N")])
        self.assertEqual(r["trade_quantities"],{"unknown":100})
        self.assertFalse(r["snapshot_reconciled"])
