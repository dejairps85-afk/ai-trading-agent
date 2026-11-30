import unittest
from decimal import Decimal as D
from fractions import Fraction
from futures_lab.research_experience_store import ExperienceStore
from futures_lab.research_shadow_challenger import compare_shadow


class ShadowChallengerTests(unittest.TestCase):
    def setUp(self):
        self.store=ExperienceStore(":memory:")
        self.addCleanup(self.store.close)

    def add(self, model, stamp, net, observed=None):
        key=f"{model}-{stamp}"
        self.store.record(id=key,symbol="WINV26",model=model,
            decision_ns=stamp,direction=1,features={
                "kind":"adaptive_shadow_v1","regime":"buy_pressure",
                "selection_end_ns":100})
        if net is not None:
            self.store.resolve(id=key,observed_ns=observed or stamp+1,net=D(net))

    def compare(self):
        return compare_shadow(self.store,symbol="WINV26",regime="buy_pressure",
            champion_id="current",challenger_id="candidate",selection_end_ns=100,
            start_ns=110,cutoff_ns=200,maturity_ns=10,min_coverage=Fraction(1),
            min_trades=2,min_improvement=D("1"),max_drawdown=D("5"))

    def test_superior_candidate_review_only(self):
        for stamp in (120,140):
            self.add("current",stamp,"1")
            self.add("candidate",stamp,"2")
        result=self.compare()
        self.assertTrue(result["screen_passed"])
        self.assertFalse(result["deployment_approved"])
        self.assertFalse(result["live_approved"])

    def test_missing_and_future_outcomes(self):
        self.add("current",120,"1")
        self.add("current",140,"1")
        self.add("candidate",120,"10")
        self.add("candidate",140,"10",observed=210)
        result=self.compare()
        self.assertFalse(result["screen_passed"])
        self.assertIn("incomplete_paired_outcomes",result["reasons"])

    def test_unpaired_decisions(self):
        self.add("current",120,"1")
        self.add("candidate",140,"10")
        self.assertIn("unpaired_decisions",self.compare()["reasons"])

    def test_excess_drawdown(self):
        for stamp,a,b in ((120,"1","-6"),(140,"1","20")):
            self.add("current",stamp,a)
            self.add("candidate",stamp,b)
        self.assertIn("excess_drawdown",self.compare()["reasons"])

    def test_no_history(self):
        self.assertFalse(self.compare()["screen_passed"])
