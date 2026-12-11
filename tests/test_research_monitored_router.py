import unittest
from decimal import Decimal
from fractions import Fraction as F
from types import SimpleNamespace
from futures_lab.research_experience_store import ExperienceStore
from futures_lab.research_flow_regime import FlowPolicy
from futures_lab.research_monitored_router import monitored_route


class MonitoredRouterTests(unittest.TestCase):
    def setUp(self):
        self.store = ExperienceStore(":memory:")
        self.addCleanup(self.store.close)
        self.selection = SimpleNamespace(symbol="WINV26", validation_end_ns=100,
            winners={"buy_pressure": "candidate"})
        self.models = {"candidate": SimpleNamespace(predict=lambda _: 1)}
        self.policy = FlowPolicy(F(3,4), F(1,4), F(1,4), 2)

    def history(self, values, regime="buy_pressure", selection_end=100):
        for i, value in enumerate(values):
            key = f"{regime}-{selection_end}-{i}"
            self.store.record(id=key, symbol="WINV26", model="candidate",
                decision_ns=110+i*2, features={"regime":regime,
                "selection_end_ns":selection_end}, direction=1)
            self.store.resolve(id=key, observed_ns=111+i*2, net=Decimal(value))

    def route(self, cutoff=200):
        return monitored_route(self.selection, self.models,
            (F(1,2),1,1,F(1,2),0,0,1), symbol="WINV26",
            as_of_ns=cutoff, policy=self.policy, store=self.store,
            window=2, min_decline=Decimal("1"))

    def test_cold_start_shadow_only(self):
        result = self.route()
        self.assertIsNone(result["direction"])
        self.assertEqual(result["shadow_direction"],1)
        self.assertEqual(result["monitor_status"],"insufficient_history")

    def test_stable_history(self):
        self.history(["2","2","2","2"])
        result = self.route()
        self.assertEqual(result["direction"],1)
        self.assertFalse(result["live_approved"])

    def test_decline_suspends(self):
        self.history(["3","3","-1","-1"])
        result = self.route()
        self.assertIsNone(result["direction"])
        self.assertEqual(result["monitor_status"],"review_required")

    def test_other_regime_and_selection_excluded(self):
        self.history(["2"]*4, regime="sell_pressure")
        self.history(["2"]*4, selection_end=90)
        self.assertEqual(self.route()["monitor_status"],"insufficient_history")

    def test_future_outcomes_excluded(self):
        self.history(["2"]*4)
        self.assertEqual(self.route(117)["monitor_status"],"insufficient_history")
