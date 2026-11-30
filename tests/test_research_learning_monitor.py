import unittest
from decimal import Decimal as D
from futures_lab.research_experience_store import ExperienceStore
from futures_lab.research_learning_monitor import monitor_learning

class MonitorTests(unittest.TestCase):
    def test_monitor(self):
        s=ExperienceStore(":memory:")
        try:
            for i,v in enumerate([10,10,-5,-5]):
                s.record(id=str(i),symbol="WINZ26",model="m",decision_ns=i*10,
                         features={},direction=1)
                s.resolve(id=str(i),observed_ns=i*10+1,net=D(v))
            def check(cutoff):
                return monitor_learning(s,symbol="WINZ26",model="m",cutoff_ns=cutoff,
                                        window=2,min_decline=D(5))
            self.assertEqual(check(31)["status"],"insufficient_history")
            r=check(32)
            self.assertTrue(r["retrain_requested"])
            self.assertEqual(r["decline"],D(15))
            self.assertFalse(r["training_approved"])
        finally:
            s.close()
