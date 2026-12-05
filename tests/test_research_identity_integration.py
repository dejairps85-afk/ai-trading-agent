import unittest
from decimal import Decimal as D
from fractions import Fraction as F
from types import SimpleNamespace
from futures_lab.research_experience_store import ExperienceStore
from futures_lab.research_identity_store import IdentityStore
from futures_lab.research_flow_regime import FlowPolicy
from futures_lab.research_shadow_experience import observe_shadow
from futures_lab.research_shadow_execution import execute_shadow
from futures_lab.research_latency import Quote


class IdentityIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.store=ExperienceStore(":memory:")
        self.addCleanup(self.store.close)
        self.execution=dict(holding_ns=10,latency_ns=1,timeout_ns=0,
            quantity=1,tick_value=D("1"),fee_per_side=D("0.5"),
            slippage_ticks=1,max_position_loss=None)
        self.meta=dict(symbol="WINV26",model_sha256="a"*64,
            capture_sha256="b"*64,template_sha256="c"*64,feature_sha256="d"*64)
        self.selection=SimpleNamespace(symbol="WINV26",validation_end_ns=100,
            winners={"buy_pressure":"candidate"})
        self.models={"candidate":SimpleNamespace(predict=lambda _:1)}
        self.policy=FlowPolicy(F(3,4),F(1,4),F(1,4),2)

    def view(self, meta):
        return IdentityStore.from_metadata(self.store,
            metadata={"candidate":dict(meta,execution=self.execution)})

    def observe(self, view, stamp):
        return observe_shadow(self.selection,self.models,
            (F(1,2),1,1,F(1,2),0,0,1),symbol="WINV26",
            as_of_ns=stamp,policy=self.policy,store=view,window=2,
            min_decline=D("1"))

    def execute(self,key,stamp,meta,execution):
        quotes=[Quote("WINV26",stamp+1,99,100,10,10),
                Quote("WINV26",stamp+12,105,106,10,10)]
        return execute_shadow(self.store,experience_id=key,quotes=quotes,
            identity_metadata=meta,**execution)

    def test_isolated_feedback(self):
        a=self.view(self.meta)
        bmeta=dict(self.meta,model_sha256="e"*64)
        b=self.view(bmeta)
        for stamp in (200,300,400,500):
            key=self.observe(a,stamp)["experience_id"]
            result=self.execute(key,stamp,self.meta,self.execution)
            self.assertTrue(result["settled"])
            self.assertEqual(result["result"].net,D("2"))
        self.assertEqual(self.observe(a,600)["direction"],1)
        self.assertIsNone(self.observe(b,600)["direction"])
        self.assertEqual(len(a.resolved_before(700)),4)
        self.assertEqual(len(b.resolved_before(700)),0)

    def test_wrong_policy_or_model_rejected(self):
        key=self.observe(self.view(self.meta),200)["experience_id"]
        with self.assertRaisesRegex(ValueError,"identity mismatch"):
            self.execute(key,200,self.meta,dict(self.execution,slippage_ticks=2))
        with self.assertRaisesRegex(ValueError,"identity mismatch"):
            self.execute(key,200,dict(self.meta,model_sha256="e"*64),self.execution)
        with self.assertRaisesRegex(ValueError,"metadata required"):
            self.execute(key,200,None,self.execution)
        self.assertEqual(self.store.resolved_before(1000),())
        self.assertTrue(self.execute(key,200,self.meta,self.execution)["settled"])
