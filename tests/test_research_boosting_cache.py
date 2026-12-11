import unittest
from unittest.mock import patch
from fractions import Fraction
from futures_lab.research_samples import Sample
from futures_lab import research_boosting as b

class BoostingCacheTests(unittest.TestCase):
    def test_cached_parity(self):
        xs=[(Fraction(i%3),Fraction(i)) for i in range(10)]
        orders=b.feature_orders(xs)
        for k in range(5):
            ys=[float((i+k)%4)/4 for i in range(10)]
            self.assertEqual(b.stump(xs,ys),b._stump(xs,ys,orders))
    def test_single_sort(self):
        rows=[Sample("WINZ26",i,i+1,i+2,(i,)*8,(-1,0,1)[i%3]) for i in range(12)]
        with patch.object(b,"feature_orders",wraps=b.feature_orders) as sort:
            model=b.fit_boosting(rows,rounds=5)
            self.assertEqual(sort.call_count,1)
            self.assertEqual(len(model.stages),5)
