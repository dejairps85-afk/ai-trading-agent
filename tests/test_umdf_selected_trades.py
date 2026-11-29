import unittest
from decimal import Decimal
from futures_lab.umdf_selected_trades import SelectedTrades

class SelectedTradesTests(unittest.TestCase):
    def setUp(self):
        self.e=SelectedTrades(42,"WINJ25",tick_size=Decimal(5))
        self.row=dict(SecurityID=42,MDEntryType="2",MDUpdateAction=0,TradeID="007",MDEntryPx=Decimal(125000),MDEntrySize=3)

    def test_extraction_before_definition(self):
        self.e.ingest(1,158,{"MDEntries":[self.row,dict(self.row,SecurityID=43)]})
        with self.assertRaises(ValueError):
            self.e.report()
        self.e.ingest(2,156,{"RelatedSym":[{"SecurityID":42,"Symbol":"WINJ25"}]})
        self.assertEqual(self.e.report()["candidates"],1)
        self.assertEqual(self.e.report()["quantity"],3)
        self.assertFalse(self.e.report()["training_approved"])

    def test_duplicate(self):
        self.e.ingest(1,158,{"MDEntries":[self.row]})
        with self.assertRaises(ValueError):
            self.e.ingest(2,158,{"MDEntries":[self.row]})

    def test_off_tick(self):
        with self.assertRaises(ValueError):
            self.e.ingest(1,158,{"MDEntries":[dict(self.row,MDEntryPx=Decimal(125001))]})

    def test_conflicting_definition(self):
        with self.assertRaises(ValueError):
            self.e.ingest(1,156,{"RelatedSym":[{"SecurityID":42,"Symbol":"WINM25"}]})

    def test_failure_invalidates_report(self):
        self.e.ingest(1,156,{"RelatedSym":[{"SecurityID":42,"Symbol":"WINJ25"}]})
        self.e.ingest(2,158,{"MDEntries":[self.row]})
        with self.assertRaises(ValueError):
            self.e.ingest(3,158,{"MDEntries":[self.row]})
        with self.assertRaisesRegex(ValueError,"Invalid extraction state"):
            self.e.report()
        with self.assertRaisesRegex(ValueError,"Invalid extraction state"):
            self.e.ingest(4,158,{"MDEntries":[]})

    def test_weighted_price(self):
        self.e.ingest(1,156,{"RelatedSym":[{"SecurityID":42,"Symbol":"WINJ25"}]})
        self.e.ingest(2,158,{"MDEntries":[self.row,dict(self.row,TradeID="008",MDEntryPx=Decimal(125010),MDEntrySize=7)]})
        r=self.e.report()
        self.assertEqual(r["quantity"],10)
        self.assertEqual(r["price_quantity_ticks"],250014)
        self.assertEqual(r["vwap_points"],"125007")
        self.assertEqual(r["exploratory"]["volume"],10)
        self.assertEqual(r["exploratory"]["median_quantity"],"5")
        self.assertFalse(r["exploratory"]["performance_evidence"])
        self.assertEqual(r["min_ticks"],25000)
        self.assertEqual(r["max_ticks"],25002)

    def test_empty_vwap(self):
        self.e.ingest(1,156,{"RelatedSym":[{"SecurityID":42,"Symbol":"WINJ25"}]})
        self.assertIsNone(self.e.report()["vwap_points"])
        self.assertIsNone(self.e.report()["exploratory"])
