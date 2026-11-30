import unittest
from decimal import Decimal as D
from fractions import Fraction as F
from types import SimpleNamespace
from futures_lab.research_experience_store import ExperienceStore
from futures_lab.research_flow_regime import FlowPolicy
from futures_lab.research_shadow_experience import observe_shadow
from futures_lab.research_shadow_execution import execute_shadow
from futures_lab.research_latency import Quote


class ShadowExecutionTests(unittest.TestCase):
    def setUp(self):
        self.store = ExperienceStore(":memory:")
        self.addCleanup(self.store.close)
        self.selection = SimpleNamespace(symbol="WINV26", validation_end_ns=100,
            winners={"buy_pressure":"candidate"})
        self.models = {"candidate":SimpleNamespace(predict=lambda _:1)}
        self.policy = FlowPolicy(F(3,4),F(1,4),F(1,4),2)

    def observe(self, stamp):
        return observe_shadow(self.selection,self.models,
            (F(1,2),1,1,F(1,2),0,0,1),symbol="WINV26",
            as_of_ns=stamp,policy=self.policy,store=self.store,
            window=2,min_decline=D("1"))

    def execute(self, key, quotes):
        return execute_shadow(self.store,experience_id=key,quotes=quotes,
            holding_ns=10,latency_ns=1,timeout_ns=0,quantity=1,
            tick_value=D("1"),fee_per_side=D("0.5"),slippage_ticks=1)

    def quotes(self, stamp):
        return [Quote("WINV26",stamp+1,99,100,10,10),
                Quote("WINV26",stamp+12,105,106,10,10)]

    def test_complete_feedback_cycle(self):
        for stamp in (200,300,400,500):
            observation=self.observe(stamp)
            self.assertIsNone(observation["direction"])
            result=self.execute(observation["experience_id"],self.quotes(stamp))
            self.assertTrue(result["settled"])
            self.assertEqual(result["result"].net,D("2"))
            self.assertFalse(result["live_approved"])
        self.assertEqual(self.observe(600)["direction"],1)
        self.assertEqual(len(self.store.resolved_before(600)),4)

    def test_no_entry_remains_unsettled(self):
        key=self.observe(200)["experience_id"]
        self.assertFalse(self.execute(key,[])["settled"])
        self.assertEqual(self.store.resolved_before(1000),())

    def test_unclosed_remains_unsettled(self):
        key=self.observe(200)["experience_id"]
        result=self.execute(key,self.quotes(200)[:1])
        self.assertEqual(result["status"],"unclosed")
        self.assertFalse(result["settled"])

    def test_duplicate_settlement_rejected(self):
        key=self.observe(200)["experience_id"]
        self.execute(key,self.quotes(200))
        with self.assertRaises(ValueError):
            self.execute(key,self.quotes(200))
