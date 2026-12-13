import unittest
from decimal import Decimal as D
from scripts.qf015_intrabar_audit import classify, clock, grid_price

class TouchTests(unittest.TestCase):
    def audit(self, seconds, side=1):
        return classify(seconds,600,side,D(1000),D(100),D(50))["status"]

    def test_order_distinct_seconds(self):
        self.assertEqual(self.audit({36001:[D(1100),D(1105)],36002:[D(945),D(950)]}),"both_target_first")
        self.assertEqual(self.audit({36001:[D(945),D(950)],36002:[D(1100),D(1105)]}),"both_stop_first")

    def test_ambiguous_second(self):
        self.assertEqual(self.audit({36002:[D(950),D(1100)]}),"both_same_second")

    def test_short(self):
        self.assertEqual(self.audit({36001:[D(900),D(905)],36002:[D(1050),D(1055)]},-1),"both_target_first")

    def test_missing_and_neither(self):
        self.assertEqual(self.audit({}),"no_prints")
        self.assertEqual(self.audit({36003:[D(980),D(1020)]}),"neither_threshold")

    def test_only_and_boundaries(self):
        self.assertEqual(self.audit({35999:[D(950),D(950)],36059:[D(1100),D(1100)],36060:[D(950),D(950)]}),"target_only")
        self.assertEqual(self.audit({36000:[D(950),D(950)]}),"stop_only")

    def test_validation(self):
        with self.assertRaises(ValueError): clock("10:60:00")
        with self.assertRaises(ValueError): grid_price("1001",D(5))

if __name__ == "__main__":
    unittest.main()
