import unittest
from decimal import Decimal
from futures_lab.research_order_book import ResearchBook

class BookTests(unittest.TestCase):
    def test_lifecycle(self):
        b=ResearchBook()
        b.reset(10, [('a','bid',100,10),('b','ask',105,10)])
        self.assertEqual(b.imbalance(),0)
        b.apply(11,'execute','b',qty=5)
        self.assertEqual(b.imbalance(),Decimal(1)/3)
        b.apply(12,'modify','a',qty=5)
        self.assertEqual(b.imbalance(),0)
        b.apply(13,'cancel','b')
        self.assertEqual(b.imbalance(),1)
        b.apply(14,'add','c',side='ask',price=105,qty=5)
        self.assertEqual(b.imbalance(),0)

    def test_gap_and_recovery(self):
        b=ResearchBook()
        b.reset(1, [])
        with self.assertRaises(ValueError):
            b.apply(3,'add','a',side='bid',price=100,qty=1)
        with self.assertRaises(ValueError):
            b.imbalance()
        b.reset(3, [('a','bid',100,1)])
        self.assertEqual(b.imbalance(),1)

    def test_overexecution(self):
        b=ResearchBook()
        b.reset(1,[('a','ask',100,2)])
        with self.assertRaises(ValueError):
            b.apply(2,'execute','a',qty=3)
        self.assertFalse(b.valid)
