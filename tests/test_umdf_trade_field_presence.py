import unittest
from decimal import Decimal
from futures_lab.umdf_selected_trades import SelectedTrades

class TradeFieldPresenceTests(unittest.TestCase):
    def test_presence_is_not_side_verification(self):
        s=SelectedTrades(42,"WINJ25",tick_size=Decimal("5"))
        s.ingest(1,156,{"RelatedSym":[{"SecurityID":42,"Symbol":"WINJ25"}]})
        e={"SecurityID":42,"MDEntryType":"2","MDUpdateAction":0,
           "TradeID":1,"MDEntryPx":Decimal("100"),"MDEntrySize":2,
           "OptionalField":None,"ExampleSide":0}
        s.ingest(2,158,{"MDEntries":[e,dict(e,SecurityID=43)]})
        r=s.report()
        self.assertEqual(r["trade_field_presence"]["TradeID"],1)
        self.assertEqual(r["trade_field_presence"]["ExampleSide"],1)
        self.assertNotIn("OptionalField",r["trade_field_presence"])
        self.assertFalse(r["side_mapping_verified"])
        self.assertFalse(r["training_approved"])
