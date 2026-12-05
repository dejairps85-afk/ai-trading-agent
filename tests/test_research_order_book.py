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

    def test_quotes_and_depth(self):
        b=ResearchBook()
        b.reset(1,[('a','bid',100,2),('b','bid',100,3),('c','ask',105,4)])
        self.assertEqual(b.best_quotes(),(Decimal(100),Decimal(105)))
        self.assertEqual(b.depth_at('bid',100),5)
        b.apply(2,'execute','a',qty=1)
        self.assertEqual(b.depth_at('bid',100),4)
        b.apply(3,'cancel','c')
        self.assertIsNone(b.best_quotes())

    def test_invalid_snapshot_blocks_signals(self):
        b=ResearchBook()
        b.reset(1,[('a','bid',100,2)])
        with self.assertRaises(ValueError):
            b.reset(2,[('b','ask',105,0)])
        self.assertFalse(b.valid)
        with self.assertRaises(ValueError):
            b.best_quotes()
        with self.assertRaises(ValueError):
            b.depth_at('bid',100)

    def test_crossed_quotes(self):
        b=ResearchBook()
        b.reset(1,[('a','bid',105,2),('b','ask',100,3)])
        self.assertIsNone(b.best_quotes())
