import unittest
from datetime import date
from fractions import Fraction
from dataclasses import replace
from futures_lab.b3_context_csv import OpenPosition
from futures_lab.b3_roll_context import roll_context

class RollTests(unittest.TestCase):
    def setUp(self):
        self.day=date(2023,6,9)
        self.a=OpenPosition(self.day,"WINM23",1,80,-20,"I")
        self.b=OpenPosition(self.day,"WINQ23",2,30,15,"I")
        self.exp={"WINM23":date(2023,6,14),"WINQ23":date(2023,8,16)}
    def test_migration(self):
        r=roll_context([self.b,self.a],family="WIN",expiries=self.exp)
        self.assertEqual(r["front"],"WINM23")
        self.assertEqual(r["coincident_change"],15)
        self.assertEqual(r["net_change"],-5)
        self.assertEqual(r["front_share"],Fraction(8,11))
        self.assertEqual(r["previous_front_share"],Fraction(20,23))
        self.assertFalse(r["rollover_confirmed"])
        self.assertFalse(r["training_approved"])
    def test_no_decline(self):
        r=roll_context([replace(self.a,change=5),self.b],family="WIN",expiries=self.exp)
        self.assertEqual(r["coincident_change"],0)
    def test_reject_incompatible(self):
        for rows,exp in [([self.a,self.a],self.exp),([self.a,self.b],{}),([self.a,replace(self.b,report_date=date(2023,6,8))],self.exp)]:
            with self.assertRaises(ValueError):
                roll_context(rows,family="WIN",expiries=exp)
