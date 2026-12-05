import unittest
from decimal import Decimal as D
from futures_lab.research_shadow_recovery import ShadowRecovery

class ShadowRecoveryTests(unittest.TestCase):
    def test_review_only(self):
        m=ShadowRecovery(min_wins=3,min_net=D(15))
        for t in range(1,4):
            r=m.observe(net=D(5),observed_ns=t,direction=1)
            self.assertEqual(r["review_requested"],t==3)
            self.assertFalse(r["resume_approved"])
        self.assertFalse(m.observe(net=D(-1),observed_ns=4,direction=-1)["review_requested"])
        with self.assertRaises(ValueError):
            m.observe(net=D(5),observed_ns=4,direction=1)

    def test_flat_resets(self):
        m=ShadowRecovery(min_wins=2,min_net=D(2))
        m.observe(net=D(2),observed_ns=1,direction=1)
        self.assertEqual(m.observe(net=D(0),observed_ns=2,direction=0)["consecutive_wins"],0)
