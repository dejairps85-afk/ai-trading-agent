import unittest
from decimal import Decimal
from fractions import Fraction
from futures_lab.umdf_trade_candidate import TradeCandidate
from futures_lab.umdf_order_book import Order
from futures_lab.umdf_sequenced_book import SequencedBook
from futures_lab.umdf_joint_window import joint_window

class JointWindowTests(unittest.TestCase):
    def test_joint_alignment(self):
        book=SequencedBook(1)
        book.initialize(1,1,[Order(1,"buy",100,3),Order(2,"sell",101,2)])
        report=book.apply(1,2,[("change",Order(1,"buy",100,6))])
        trades=[(8,TradeCandidate("WINZ26",1,Decimal(500),100,1,100),"B")]
        def run(sid=1,stamp=9):
            return joint_window("WINZ26",sid,0,10,trades,[(stamp,report)],book,
                max_book_age_ns=2,side_mapping={"B":"buy"},min_delta=50,max_displacement=1)
        result=run()
        self.assertEqual(result["trade_window"].features.liquidity.imbalance,Fraction(1,2))
        self.assertEqual(result["liquidity_context"]["window"]["relative_liquidity_pressure"],1)
        self.assertFalse(result["training_approved"])
        self.assertFalse(result["trade_alignment_verified"])
        for sid,stamp in [(2,9),(1,10),(1,7)]:
            with self.assertRaises(ValueError):
                run(sid,stamp)
