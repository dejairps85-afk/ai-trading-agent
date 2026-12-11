import unittest
from decimal import Decimal as D
from types import SimpleNamespace
from futures_lab.research_latency import Quote
from futures_lab.research_stress import Stress
from futures_lab.research_adaptive_stress_review import adaptive_stress_review


class AdaptiveStressReviewTests(unittest.TestCase):
    def setUp(self):
        self.report=dict(capture_fully_verified=True,provenance_verified=True,
            catalog_verified=True,decoder_verified=True,capture_kind="production",
            date_audit={"date_consistent":True},failures=[],template_compile_errors=[],
            capture_sha256="a"*64,template_sha256="b"*64)
        self.calls=[]
        self.cycle=dict(status="offline_research_completed",
            candidate=SimpleNamespace(decide=self.predict),
            research=dict(status="candidate_trained",capture_sha256="a"*64,
                          template_sha256="b"*64))
        self.samples=[SimpleNamespace(symbol="WINV26",start_ns=t-1,
            end_ns=t,inputs=(1,)) for t in (110,140)]
        self.quotes=[Quote("WINV26",t+o,b,a,10,10)
            for t in (110,140) for o,b,a in ((1,99,100),(12,105,106))]

    def predict(self,inputs):
        self.calls.append(inputs)
        return SimpleNamespace(direction=1)

    def review(self,**changes):
        args=dict(cycle=self.cycle,report=self.report,samples=self.samples,
            quotes=self.quotes,scenarios=[Stress("mild",extra_fee_per_side=D("0.25"))],
            symbol="WINV26",champion=("c"*64,lambda _:-1),
            candidate_digest="d"*64,feature_sha256="e"*64,
            holdout_start_ns=100,review_as_of_ns=200,train_end_ns=90,
            replay_options=dict(initial_equity=D("100"),max_drawdown=D("50"),
                max_quantity=1,holding_ns=10,latency_ns=1,timeout_ns=0,
                quantity=1,tick_value=D("1"),fee_per_side=D("0.5"),slippage_ticks=1),
            comparison_policy=dict(min_trades=2,min_improvement=D("1"),
                                   max_drawdown=D("20")))
        args.update(changes)
        return adaptive_stress_review(**args)

    def test_candidate_review_without_promotion(self):
        r=self.review()
        self.assertTrue(r["screen_passed"])
        self.assertEqual(r["status"],"review_only")
        self.assertEqual(self.calls,[(1,)])
        for k in ("training_approved","deployment_approved","live_approved",
                  "artifact_authenticity_verified"):
            self.assertFalse(r[k])

    def test_cost_stress_rejects_candidate(self):
        r=self.review(scenarios=[Stress("fees",extra_fee_per_side=D("2"))])
        self.assertFalse(r["screen_passed"])
        self.assertEqual(r["failed_scenarios"],("fees",))

    def test_missing_candidate_and_unverified_capture(self):
        self.assertEqual(self.review(cycle={})["status"],"no_candidate")
        self.assertEqual(self.review(report={})["status"],"capture_rejected")
        self.assertEqual(self.calls,[])

    def test_capture_mismatch_and_chronology(self):
        with self.assertRaises(ValueError):
            self.review(report=dict(self.report,capture_sha256="f"*64))
        with self.assertRaises(ValueError):
            self.review(train_end_ns=100)
        self.assertEqual(self.calls,[])
