import unittest
from decimal import Decimal
from fractions import Fraction
from futures_lab.umdf_trade_candidate import TradeCandidate
from futures_lab.umdf_order_book import Order
from futures_lab.umdf_sequenced_book import SequencedBook
from futures_lab.umdf_joint_window import joint_window
from futures_lab.research_joint_inputs import joint_inputs

class JointInputsTests(unittest.TestCase):
    def test_features_and_missing_pressure(self):
        book=SequencedBook(1)
        book.initialize(1,1,[Order(1,"buy",100,3),Order(2,"sell",101,2)])
        report=book.apply(1,2,[])
        trades=[(8,TradeCandidate("WINZ26",1,Decimal(500),100,1,100),"B")]
        joint=joint_window("WINZ26",1,0,10,trades,[(9,report)],book,
            max_book_age_ns=2,side_mapping={"B":"buy"},min_delta=50,max_displacement=1)
        row=joint_inputs(joint)
        self.assertEqual(row["inputs"],(1,1,1,Fraction(1,5),Fraction(1,10),None,0))
        self.assertEqual(row["missing_features"],("liquidity_pressure",))
        self.assertFalse(row["training_approved"])
        self.assertNotIn("target",row)
        joint["liquidity_context"]["end_ns"]=11
        with self.assertRaises(ValueError):
            joint_inputs(joint)
