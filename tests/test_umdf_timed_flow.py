import unittest
from decimal import Decimal
from futures_lab.umdf_trade_candidate import TradeCandidate
from futures_lab.umdf_timed_flow import timed_flow

class TimedFlowTests(unittest.TestCase):
    def trade(self,tid,sid=1):
        return TradeCandidate("WINZ26",sid,Decimal("130000"),2,tid,26000)
    def run_flow(self,rows):
        return timed_flow(rows,window_ns=10,side_mapping={"B":"buy"})
    def test_boundaries(self):
        r=self.run_flow([(9,self.trade(1),"B"),(10,self.trade(2),None)])
        self.assertEqual([(x[0],x[1],x[4].buy,x[4].unknown) for x in r],[(0,10,2,0),(10,20,0,2)])
    def test_duplicate(self):
        with self.assertRaises(ValueError):
            self.run_flow([(9,self.trade(1),"B"),(10,self.trade(1),"B")])
    def test_regression(self):
        with self.assertRaises(ValueError):
            self.run_flow([(10,self.trade(1),"B"),(9,self.trade(2),"B")])
    def test_separate_instruments(self):
        self.assertEqual(len(self.run_flow([(1,self.trade(1,1),"B"),(1,self.trade(1,2),"B")])),2)
