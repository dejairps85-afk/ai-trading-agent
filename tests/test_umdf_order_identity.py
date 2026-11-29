import unittest
from futures_lab.umdf_order_book import Order, OrderBook

class IdentityTests(unittest.TestCase):
    def test_distinct_typed_ids(self):
        book=OrderBook()
        a=Order(1,"buy",100,2)
        b=Order("1","buy",100,3)
        c=Order("001-A","sell",101,4)
        book.initialize([a,b,c])
        self.assertEqual(book.levels("buy"),((100,5),))
        book.apply([("delete",b)])
        self.assertEqual(book.levels("buy"),((100,2),))
        self.assertEqual(book.levels("sell"),((101,4),))
    def test_invalid_ids(self):
        for value in (True,0,""," ","a\n","x"*129):
            book=OrderBook()
            with self.assertRaises(ValueError):
                book.initialize([Order(value,"buy",100,1)])
            self.assertFalse(book.valid)
