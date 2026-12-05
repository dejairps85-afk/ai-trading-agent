import unittest
from unittest.mock import patch
from decimal import Decimal as D
from futures_lab.research_experience_store import ExperienceStore
from futures_lab.research_identity_store import IdentityStore
from futures_lab.research_adaptive_retrain import adaptive_retrain


class AdaptiveRetrainTests(unittest.TestCase):
    def setUp(self):
        self.store=ExperienceStore(":memory:")
        self.addCleanup(self.store.close)
        self.meta=dict(symbol="WINV26",model_sha256="a"*64,
            capture_sha256="b"*64,template_sha256="c"*64,feature_sha256="d"*64,
            execution=dict(holding_ns=10,latency_ns=1,timeout_ns=0,quantity=1,
                tick_value=D("1"),fee_per_side=D("0.5"),slippage_ticks=1,
                max_position_loss=None))
        self.view=IdentityStore.from_metadata(self.store,metadata={"m":self.meta})
        self.report=dict(capture_fully_verified=True,provenance_verified=True,
            catalog_verified=True,decoder_verified=True,capture_kind="production",
            date_audit={"date_consistent":True},failures=[],template_compile_errors=[],
            capture_sha256="b"*64,template_sha256="c"*64)

    def history(self, values):
        for i,net in enumerate(values):
            stamp=10+i*10
            key=self.view.record(id=str(i),symbol="WINV26",model="m",
                decision_ns=stamp,direction=1,features={})
            self.store.resolve(id=key,observed_ns=stamp+1,net=D(net))

    def run_cycle(self,report=None,meta=None,test_start=80):
        return adaptive_retrain(self.store,self.report if report is None else report,[],
            metadata=self.meta if meta is None else meta,model="m",symbol="WINV26",
            cutoff_ns=100,window=2,min_decline=D("1"),
            split_options=dict(validation_start=50,test_start=test_start),min_samples=2)

    @patch("futures_lab.research_adaptive_retrain.capture_retrain")
    def test_stable_or_insufficient_history_never_fits(self,fit):
        self.assertEqual(self.run_cycle()["status"],"no_retrain_requested")
        self.history(["2","2","2","2"])
        self.assertEqual(self.run_cycle()["status"],"no_retrain_requested")
        fit.assert_not_called()

    @patch("futures_lab.research_adaptive_retrain.capture_retrain")
    def test_decline_requires_verified_capture(self,fit):
        self.history(["2","2","-1","-1"])
        self.assertEqual(self.run_cycle({})["status"],"capture_rejected")
        fit.assert_not_called()

    @patch("futures_lab.research_adaptive_retrain.capture_retrain")
    def test_decline_requests_offline_candidate_only(self,fit):
        self.history(["2","2","-1","-1"])
        fit.return_value={"candidate":"synthetic"}
        result=self.run_cycle()
        fit.assert_called_once()
        self.assertEqual(result["candidate"],"synthetic")
        for key in ("training_approved","deployment_approved","live_approved"):
            self.assertFalse(result[key])

    @patch("futures_lab.research_adaptive_retrain.capture_retrain")
    def test_future_cutoff_and_other_identity(self,fit):
        self.history(["2","2","-1","-1"])
        with self.assertRaises(ValueError):
            self.run_cycle(test_start=101)
        self.assertEqual(self.run_cycle(meta=dict(self.meta,model_sha256="e"*64))
                         ["status"],"no_retrain_requested")
        fit.assert_not_called()
