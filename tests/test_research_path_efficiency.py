import unittest
from fractions import Fraction
from types import SimpleNamespace
from futures_lab.research_trade_windows import event_samples

class PathEfficiencyTests(unittest.TestCase):
    def test_exact_efficiency_and_feature_isolation(self):
        for prices,expected in [([10,11,12,13],Fraction(1)),
            ([13,12,11,10],Fraction(-1)),([10,12,10,11],Fraction(1,5)),
            ([10,10,10,10],Fraction(0))]:
            with self.subTest(prices=prices):
                rows=[SimpleNamespace(symbol="WINJ25",security_id=42,trade_id=i,
                    quantity=1,ticks=p) for i,p in enumerate(prices+[12]*4,1)]
                a=event_samples(rows,window=4)
                b=event_samples(rows,window=4,feature_set="path_v2")
                x,y=a["samples"][0],b["samples"][0]
                self.assertEqual(y["inputs"][3],expected)
                self.assertEqual(x["inputs"][:3]+x["inputs"][4:],y["inputs"][:3]+y["inputs"][4:])
                self.assertEqual(x["target"],y["target"])
                self.assertEqual(b["feature_names"][3],"signed_path_efficiency")
                self.assertFalse(b["training_approved"])
                rows[-1].ticks=20
                self.assertEqual(event_samples(rows,window=4,feature_set="path_v2")["samples"][0]["inputs"],y["inputs"])
    def test_unknown_feature_set(self):
        with self.assertRaises(ValueError):
            event_samples([],feature_set="unknown")
