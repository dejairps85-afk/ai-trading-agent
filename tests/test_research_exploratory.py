import unittest
from types import SimpleNamespace
from futures_lab.research_exploratory import describe_candidates

def trade(i,q=1,ticks=25000,symbol="WINJ25"):
    return SimpleNamespace(trade_id=i,quantity=q,ticks=ticks,symbol=symbol,security_id=42)

class ExploratoryTests(unittest.TestCase):
    def test_description(self):
        r=describe_candidates([trade(1),trade(2,3,25004)])
        self.assertEqual(r["volume"],4)
        self.assertEqual(r["median_quantity"],"2")
        self.assertEqual(r["vwap_ticks"],"25003")
        self.assertEqual(r["single_contract_trades"],1)
        self.assertFalse(r["training_approved"])
        self.assertFalse(r["performance_evidence"])
    def test_rejections(self):
        for rows in ([],[trade(1),trade(1)],[trade(1,0)],[trade(1,ticks=0)],[trade(1),trade(2,symbol="WDOJ25")]):
            with self.assertRaises(ValueError):
                describe_candidates(rows)
