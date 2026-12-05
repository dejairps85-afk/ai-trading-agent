import unittest
from fractions import Fraction
from futures_lab.umdf_order_book import Order
from futures_lab.research_pretrade_features import pretrade_windows

class PretradeFeatureTests(unittest.TestCase):
    def test_completed_window(self):
        events=[(1,"snapshot",1,10,[Order(1,"buy",100,5),Order(2,"sell",102,5)]),
                (2,"trade",1,None,("a",102,3)),
                (3,"trade",1,None,("b",100,1)),
                (11,"trade",1,None,("c",101,2))]
        rows=list(pretrade_windows(events,security_id=1,max_age_ns=20,window_ns=10))
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0]["inputs"],(Fraction(1,2),1,2,0,-2,4))
        self.assertFalse(rows[0]["aggressor_verified"])
        self.assertFalse(rows[0]["training_approved"])
