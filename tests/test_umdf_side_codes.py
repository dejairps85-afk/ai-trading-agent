import unittest
from decimal import Decimal
from futures_lab.umdf_selected_trades import SelectedTrades

class SideCodeTests(unittest.TestCase):
    def test_bounded_typed_codes(self):
        s=SelectedTrades(42,"WINJ25",tick_size=Decimal("5"))
        s.ingest(1,156,{"RelatedSym":[{"SecurityID":42,"Symbol":"WINJ25"}]})
        entries=[{"SecurityID":42,"MDEntryType":"2","MDUpdateAction":0,
                  "TradeID":i+1,"MDEntryPx":Decimal("100"),"MDEntrySize":1,
                  "AggressorSide":v} for i,v in enumerate([1,"1"]+list(range(2,34)))]
        s.ingest(2,158,{"MDEntries":entries})
        r=s.report()
        counts=r["side_field_values"]["AggressorSide"]
        self.assertEqual(len(counts),32)
        self.assertEqual(counts["int:1"],1)
        self.assertEqual(counts["str:1"],1)
        self.assertEqual(r["side_field_overflow"]["AggressorSide"],2)
        self.assertFalse(r["side_mapping_verified"])
