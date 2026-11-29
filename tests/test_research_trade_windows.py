import unittest
from fractions import Fraction
from types import SimpleNamespace
from futures_lab.research_trade_windows import event_samples

def rows(prices):
    return [SimpleNamespace(symbol="WINJ25",security_id=42,trade_id=i,quantity=1,ticks=p) for i,p in enumerate(prices,1)]

class EventWindowTests(unittest.TestCase):
    def test_future_changes_label_not_inputs(self):
        a=event_samples(rows([100,102,103,105]),window=2)
        b=event_samples(rows([100,102,101,99]),window=2)
        x,y=a["samples"][0],b["samples"][0]
        self.assertEqual(x["inputs"],(2,2,2,Fraction(1),Fraction(1),2,1,Fraction(1)))
        self.assertEqual(x["inputs"],y["inputs"])
        self.assertEqual((x["target"],y["target"]),(1,-1))
        self.assertEqual((x["start"],x["end"],x["label_end"]),(0,2,4))
        self.assertFalse(a["performance_evidence"])
    def test_incomplete_window(self):
        self.assertEqual(event_samples(rows([100,101,102]),window=2)["samples"],())
    def test_invalid_window(self):
        with self.assertRaises(ValueError):
            event_samples(rows([100,101]),window=1)
