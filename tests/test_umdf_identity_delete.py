import unittest
from futures_lab.umdf_order_book import Order, DeleteOrder
from futures_lab.umdf_sequenced_book import SequencedBook

class DeleteTests(unittest.TestCase):
    def test_delete(self):
        book=SequencedBook(10)
        book.initialize(10,1,[Order("A","buy",100,5),Order("B","buy",100,2),Order("C","sell",101,3)])
        book.apply(10,2,[("delete",DeleteOrder("A","buy"))])
        self.assertEqual(book.levels("buy"),((100,2),))
        self.assertEqual(book.metrics().bid_quantity,2)
    def test_reject(self):
        for deletion in (DeleteOrder("missing","buy"),DeleteOrder("A","sell"),DeleteOrder(True,"buy")):
            book=SequencedBook(10)
            book.initialize(10,1,[Order("A","buy",100,5)])
            with self.assertRaises(ValueError):
                book.apply(10,2,[("delete",deletion)])
            with self.assertRaises(RuntimeError):
                book.levels("buy")
