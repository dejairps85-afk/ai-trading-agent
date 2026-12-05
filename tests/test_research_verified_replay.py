import unittest
from decimal import Decimal as D
from types import SimpleNamespace
from futures_lab.research_latency import Quote
from futures_lab.research_verified_replay import verified_replay


class VerifiedReplayTests(unittest.TestCase):
    def setUp(self):
        self.report=dict(capture_fully_verified=True,provenance_verified=True,
            catalog_verified=True,decoder_verified=True,capture_kind="production",
            date_audit={"date_consistent":True},failures=[],template_compile_errors=[],
            capture_sha256="a"*64,template_sha256="b"*64)
        self.samples=[SimpleNamespace(symbol="WINV26",start_ns=t-1,
            end_ns=t,inputs=(1,)) for t in (110,140)]
        self.quotes=[Quote("WINV26",t+o,b,a,10,10)
            for t in (110,140) for o,b,a in ((1,99,100),(12,105,106))]
        self.options=dict(initial_equity=D("100"),max_drawdown=D("50"),
            max_quantity=1,holding_ns=10,latency_ns=1,timeout_ns=0,
            quantity=1,tick_value=D("1"),fee_per_side=D("0.5"),slippage_ticks=1)

    def replay(self,**changes):
        args=dict(report=self.report,samples=self.samples,quotes=self.quotes,
            symbol="WINV26",champion=("c"*64,lambda _:-1),
            challenger=("d"*64,lambda _:1),feature_sha256="e"*64,
            replay_options=self.options,test_start_ns=100,test_end_ns=200,
            train_end_ns=90,comparison_policy=dict(min_trades=2,
                min_improvement=D("1"),max_drawdown=D("20")))
        args.update(changes)
        return verified_replay(**args)

    def test_verified_metadata_replay(self):
        r=self.replay()
        self.assertTrue(r["screen_passed"])
        self.assertNotEqual(r["champion"].model_id,r["challenger"].model_id)
        self.assertFalse(r["artifact_authenticity_verified"])
        self.assertFalse(r["live_approved"])

    def test_capture_rejected_before_consuming_samples(self):
        def forbidden():
            raise AssertionError("Rejected capture consumed")
            yield
        r=self.replay(report={},samples=forbidden())
        self.assertFalse(r["screen_passed"])

    def test_policy_change_changes_identity(self):
        a=self.replay()
        b=self.replay(replay_options=dict(self.options,fee_per_side=D("1")))
        self.assertNotEqual(a["champion"].model_id,b["champion"].model_id)

    def test_wrong_contract_or_digest_rejected(self):
        with self.assertRaises(ValueError):
            self.replay(symbol="WDOV26")
        with self.assertRaises(ValueError):
            self.replay(feature_sha256="unknown")
        with self.assertRaises(ValueError):
            self.replay(challenger=("c"*64,lambda _:1))
