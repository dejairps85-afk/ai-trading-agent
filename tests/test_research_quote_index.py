import unittest
from futures_lab.research_latency import Quote,QuoteIndex,select_fill

class QuoteIndexTests(unittest.TestCase):
    def test_parity(self):
        rows=[Quote("WINZ26",i*2,100+i,101+i,5,5) for i in range(100)]
        index=QuoteIndex(rows)
        for t in range(205):
            for side in ("buy","sell"):
                options=dict(symbol="WINZ26",side=side,decision_ns=t,latency_ns=1,timeout_ns=1,quantity=1)
                self.assertEqual(select_fill(rows,**options),select_fill(index,**options))
    def test_invalid_tail(self):
        q=Quote("WINZ26",1,100,101,5,5)
        with self.assertRaises(ValueError):
            QuoteIndex([q,q])
    def test_empty(self):
        self.assertIsNone(select_fill(QuoteIndex([]),symbol="WINZ26",side="buy",decision_ns=1,latency_ns=1,timeout_ns=0,quantity=1))
