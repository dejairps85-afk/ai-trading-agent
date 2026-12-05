import unittest
from decimal import Decimal as D
from futures_lab.research_loss_guard import LossGuard

class LossGuardTests(unittest.TestCase):
    def test_halt(self):
        g=LossGuard(max_consecutive_losses=3,max_drawdown=D(1000))
        for t in (1,2,3):
            r=g.observe(net=D(-52),observed_ns=t)
        self.assertTrue(r["halted"])
        self.assertEqual(r["net"],D(-156))
        with self.assertRaises(ValueError):
            g.observe(net=D(-52),observed_ns=4)
    def test_drawdown(self):
        g=LossGuard(max_consecutive_losses=5,max_drawdown=D(50))
        g.observe(net=D(100),observed_ns=1)
        self.assertTrue(g.observe(net=D(-50),observed_ns=2)["halted"])
