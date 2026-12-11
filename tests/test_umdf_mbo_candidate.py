import unittest
from decimal import Decimal
from futures_lab.umdf_mbo_candidate import normalize_offer
from futures_lab.umdf_order_book import Order, DeleteOrder

class MboCandidateTest(unittest.TestCase):
    def normalize(self, fields):
        return normalize_offer(fields,tick_size=Decimal("5"),
                               side_codes={"0":"buy","1":"sell"},
                               action_codes={0:"add",1:"change",2:"delete"})

    def test_add(self):
        self.assertEqual(self.normalize(dict(MDEntryType="0",MDUpdateAction=0,
            OrderID=123,MDEntryPx=Decimal("100"),MDEntrySize=8)),
            ("add",Order(123,"buy",20,8)))

    def test_delete(self):
        self.assertEqual(self.normalize(dict(MDEntryType="1",MDUpdateAction=2,
            OrderID=123)),("delete",DeleteOrder(123,"sell")))

    def test_unknown_action(self):
        with self.assertRaises(ValueError):
            self.normalize(dict(MDEntryType="0",MDUpdateAction=99,OrderID=123))
