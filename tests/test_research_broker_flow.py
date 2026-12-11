import unittest
from fractions import Fraction as F
from futures_lab.research_broker_flow import broker_flow

class BrokerFlowTests(unittest.TestCase):
    def test_flow(self):
        r=broker_flow([(1,5,"BUY","A"),(1,3,"BUY","A"),(2,4,"RLP","A"),
                       (3,2,"SELL","B"),(4,1,"SELL",None)])
        self.assertEqual(r["delta"],5)
        self.assertEqual(r["unknown"],4)
        self.assertEqual(r["aggression_coverage"],F(11,15))
        self.assertEqual(r["broker_coverage"],F(10,15))
        self.assertEqual(r["longest_buy_run"],2)
        self.assertEqual(r["longest_sell_run"],2)
        self.assertEqual(r["current_run"],-2)
        self.assertEqual(r["brokers"][0]["share"],F(4,5))
        self.assertFalse(r["live_approved"])
    def test_unknown_breaks_run(self):
        r=broker_flow([(1,1,"BUY","A"),(2,1,"UNKNOWN",None),(3,1,"BUY","A")])
        self.assertEqual(r["longest_buy_run"],1)
    def test_invalid(self):
        for trades in ([],[(1,0,"BUY","A")],[(2,1,"BUY","A"),(1,1,"SELL","B")]):
            with self.assertRaises(ValueError):
                broker_flow(trades)
