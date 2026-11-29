import unittest
from futures_lab.umdf_order_book import Order, OrderBook, DeleteOrder

class LiquidityTests(unittest.TestCase):
    def test_transitions(self):
        book=OrderBook()
        book.initialize([Order("A","buy",100,5),Order("B","sell",101,4)])
        result=book.apply([("change",Order("A","buy",100,7)),
                           ("change",Order("A","buy",100,6)),
                           ("change",Order("B","sell",102,3)),
                           ("add",Order("C","buy",99,2)),
                           ("delete",DeleteOrder("A","buy"))])
        self.assertEqual(result["changes"]["buy"],dict(added=2,removed=6,increased=2,decreased=1,repriced_out=0,repriced_in=0))
        self.assertEqual(result["changes"]["sell"]["repriced_out"],4)
        self.assertEqual(result["changes"]["sell"]["repriced_in"],3)
        self.assertEqual(book.levels("buy"),((99,2),))
        self.assertFalse(result["execution_attribution_verified"])
        self.assertFalse(result["training_approved"])
