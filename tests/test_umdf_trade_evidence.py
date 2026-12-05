import unittest
from decimal import Decimal
from futures_lab.umdf_trade_evidence import TradeEvidence

class TradeEvidenceTests(unittest.TestCase):
    def test_selected_instrument(self):
        e=TradeEvidence(42)
        row=dict(SecurityID=42,MDEntryType="2",MDUpdateAction=0,TradeID="007",MDEntryPx=Decimal("125000"),MDEntrySize=2)
        e.ingest(1,158,{"MDEntries":[row,dict(row,MDUpdateAction=1),dict(row,SecurityID=43),dict(row,MDEntryType="0")]})
        r=e.report()
        self.assertEqual(r["events"],2)
        self.assertEqual(r["actions"],{"0":1,"1":1})
        self.assertEqual(r["distinct_ids"],1)
        self.assertEqual(r["repeated_ids"],1)
        self.assertEqual(r["missing"],{"MDEntryTime":2,"MDEntryDate":2})
        self.assertFalse(r["training_approved"])

    def test_missing_fields(self):
        e=TradeEvidence(42)
        e.ingest(1,158,{"MDEntries":[{"SecurityID":42,"MDEntryType":"2"}]})
        r=e.report()
        self.assertEqual(r["invalid_price"],1)
        self.assertEqual(r["invalid_quantity"],1)
        self.assertEqual(r["missing"]["TradeID"],1)
        self.assertEqual(r["distinct_ids"],0)
