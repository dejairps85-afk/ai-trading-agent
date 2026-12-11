import unittest
from futures_lab.umdf_pretrade_alignment import align_pretrade
from futures_lab.umdf_order_book import Order

class PretradeTests(unittest.TestCase):
    def test_causal(self):
        events=[(1,"snapshot",1,10,[Order(1,"buy",100,5),Order(2,"sell",102,6)]),
                (2,"trade",1,None,("a",102,1)),
                (3,"update",1,11,[("change",Order(2,"sell",103,6))]),
                (4,"trade",1,None,("b",102,1))]
        a,b=list(align_pretrade(events,security_id=1,max_age_ns=5))
        self.assertEqual(a["inferred_side"],"buy")
        self.assertEqual(b["inferred_side"],"unknown")
        self.assertFalse(a["aggressor_verified"])
        self.assertEqual(a["metrics"].ask_ticks,102)
        events[2]=(3,"update",1,12,[])
        with self.assertRaises(ValueError):
            list(align_pretrade(events,security_id=1,max_age_ns=5))

    def test_same_timestamp_rejected(self):
        events=[(1,"snapshot",1,10,[Order(1,"buy",100,5),Order(2,"sell",102,6)]),
                (1,"trade",1,None,("a",102,1))]
        with self.assertRaises(ValueError):
            list(align_pretrade(events,security_id=1,max_age_ns=5))
