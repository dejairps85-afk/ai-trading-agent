import unittest
from decimal import Decimal
from futures_lab.umdf_selected_trades import SelectedTrades

class BookEvidenceTests(unittest.TestCase):
    def test_selected_book_updates_are_diagnostic_only(self):
        s=SelectedTrades(42,"WINJ25",tick_size=Decimal("5"))
        s.ingest(1,156,{"RelatedSym":[{"SecurityID":42,"Symbol":"WINJ25"}]})
        e={"SecurityID":42,"MDEntryType":"0","MDUpdateAction":0,"OrderID":"a","MDEntryPx":Decimal("100")}
        s.ingest(2,158,{"MDEntries":[e,dict(e,MDUpdateAction=2,MDEntryPx=None),
            dict(e,MDEntryType="1"),dict(e,SecurityID=43)]})
        r=s.report()
        b=r["book_evidence"]
        self.assertEqual(b["actions"],{"0":{"0":1,"2":1},"1":{"0":1}})
        self.assertEqual(b["field_presence"]["0"]["OrderID"],2)
        self.assertEqual(b["field_presence"]["0"]["MDEntryPx"],1)
        self.assertEqual(b["fields_by_action"]["0"]["0"]["MDEntryPx"],1)
        self.assertNotIn("MDEntryPx",b["fields_by_action"]["0"]["2"])
        self.assertEqual(b["fields_by_action"]["0"]["2"]["OrderID"],1)
        self.assertFalse(b["book_reconstructed"])
        self.assertFalse(b["semantics_verified"])
        self.assertEqual(r["candidates"],0)
