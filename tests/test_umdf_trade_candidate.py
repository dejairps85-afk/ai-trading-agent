import unittest
from decimal import Decimal
from futures_lab.umdf_incremental import RoutedEntry
from futures_lab.umdf_trade_candidate import extract_candidates

class CandidateTests(unittest.TestCase):
    def entry(self,price="130005",qty=2):
        return RoutedEntry("WINZ26",1,tuple(dict(MDEntryType="2",MDUpdateAction=0,MDEntryPx=Decimal(price),MDEntrySize=qty,TradeID=7).items()))
    def extract(self,entries):
        return extract_candidates(entries,trade_type="2",new_action=0,tick_sizes={"WIN":Decimal("5")})
    def test_valid(self):
        candidate=self.extract([self.entry()])[0]
        self.assertEqual((candidate.ticks,candidate.quantity),(26001,2))
    def test_invalid(self):
        for entries in ([self.entry("130001")],[self.entry(qty=0)],[self.entry(),self.entry()]):
            with self.assertRaises(ValueError):
                self.extract(entries)

    def test_string_ids_preserved(self):
        from futures_lab.umdf_trade_ledger import TradeLedger
        entries=[]
        for tid in ("007","7","ABC-7"):
            fields=dict(self.entry().fields)
            fields["TradeID"]=tid
            entries.append(RoutedEntry("WINZ26",1,tuple(fields.items())))
        trades=self.extract(entries)
        self.assertEqual(tuple(t.trade_id for t in trades),("007","7","ABC-7"))
        ledger=TradeLedger()
        self.assertEqual(len(ledger.ingest(1,trades)),3)
        self.assertEqual(ledger.ingest(2,trades),())

    def test_invalid_ids(self):
        for tid in (None,""," ","a\n",True,0):
            fields=dict(self.entry().fields)
            fields["TradeID"]=tid
            with self.assertRaises(ValueError):
                self.extract([RoutedEntry("WINZ26",1,tuple(fields.items()))])
