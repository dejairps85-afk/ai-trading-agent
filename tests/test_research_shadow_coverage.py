import unittest
from decimal import Decimal
from fractions import Fraction
from futures_lab.research_experience_store import ExperienceStore
from futures_lab.research_shadow_coverage import shadow_coverage


class ShadowCoverageTests(unittest.TestCase):
    def setUp(self):
        self.store = ExperienceStore(":memory:")
        self.addCleanup(self.store.close)

    def add(self, key, stamp, observed=None, regime="buy_pressure"):
        self.store.record(id=key, symbol="WINV26", model="candidate",
            decision_ns=stamp, direction=1,
            features={"kind":"adaptive_shadow_v1","regime":regime,
                      "selection_end_ns":100})
        if observed is not None:
            self.store.resolve(id=key, observed_ns=observed, net=Decimal("0"))

    def audit(self):
        return shadow_coverage(self.store,symbol="WINV26",model="candidate",
            selection_end_ns=100,regime="buy_pressure",cutoff_ns=200,
            maturity_ns=20,min_coverage=Fraction(3,4))

    def test_missing_and_future_outcomes(self):
        self.add("closed",110,120)
        self.add("missing",130)
        self.add("future",140,210)
        self.add("pending",190)
        self.add("other",150,160,regime="sell_pressure")
        result=self.audit()
        self.assertEqual((result["mature"],result["resolved"],
                          result["unresolved"],result["pending"]),(3,1,2,1))
        self.assertEqual(result["coverage"],Fraction(1,3))
        self.assertFalse(result["coverage_passed"])

    def test_no_history_fails_closed(self):
        self.assertIsNone(self.audit()["coverage"])
        self.assertFalse(self.audit()["coverage_passed"])

    def test_complete_coverage(self):
        self.add("closed",110,120)
        result=self.audit()
        self.assertTrue(result["coverage_passed"])
        self.assertFalse(result["live_approved"])
        self.assertFalse(result["training_approved"])
