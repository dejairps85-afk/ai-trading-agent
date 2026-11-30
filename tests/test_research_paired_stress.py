import unittest
from decimal import Decimal as D
from types import SimpleNamespace
from futures_lab.research_latency import Quote
from futures_lab.research_stress import Stress
from futures_lab.research_paired_stress import paired_stress


class PairedStressTests(unittest.TestCase):
    def setUp(self):
        self.report=dict(capture_fully_verified=True,provenance_verified=True,
            catalog_verified=True,decoder_verified=True,capture_kind="production",
            date_audit={"date_consistent":True},failures=[],template_compile_errors=[],
            capture_sha256="a"*64,template_sha256="b"*64)
        self.samples=[SimpleNamespace(symbol="WINV26",start_ns=t-1,
            end_ns=t,inputs=(1,)) for t in (110,140)]
        self.quotes=[Quote("WINV26",t+o,b,a,10,10)
            for t in (110,140) for o,b,a in ((1,99,100),(12,105,106))]
        self.calls=[]
        self.options=dict(initial_equity=D("100"),max_drawdown=D("50"),
            max_quantity=1,holding_ns=10,latency_ns=1,timeout_ns=0,
            quantity=1,tick_value=D("1"),fee_per_side=D("0.5"),slippage_ticks=1)

    def predict(self,inputs):
        self.calls.append(inputs)
        return 1

    def run_stress(self,scenarios,**changes):
        args=dict(report=self.report,samples=self.samples,quotes=self.quotes,
            scenarios=scenarios,symbol="WINV26",champion=("c"*64,lambda _:-1),
            challenger=("d"*64,self.predict),feature_sha256="e"*64,
            replay_options=self.options,test_start_ns=100,test_end_ns=200,
            train_end_ns=90,comparison_policy=dict(min_trades=2,
                min_improvement=D("1"),max_drawdown=D("20")))
        args.update(changes)
        return paired_stress(**args)

    def test_cost_stress_rejects_baseline_winner(self):
        r=self.run_stress([Stress("fees",extra_fee_per_side=D("2"))])
        self.assertTrue(r["scenarios"]["baseline"]["screen_passed"])
        self.assertEqual(r["scenarios"]["fees"]["challenger"].net,D("-4"))
        self.assertEqual(r["failed_scenarios"],("fees",))
        self.assertFalse(r["screen_passed"])
        self.assertFalse(r["live_approved"])

    def test_predictions_frozen_for_identical_inputs(self):
        r=self.run_stress([Stress("mild",extra_fee_per_side=D("0.25"))])
        self.assertEqual(self.calls,[(1,)])
        self.assertTrue(r["screen_passed"])
        self.assertFalse(r["deployment_approved"])

    def test_invalid_scenarios(self):
        for scenarios in ([],[Stress("baseline")],[Stress("x"),Stress("x")],
                          [Stress("negative",extra_latency_ns=-1)]):
            with self.subTest(scenarios=scenarios):
                with self.assertRaises(ValueError):
                    self.run_stress(scenarios)
        self.assertEqual(self.calls,[])

    def test_unverified_capture_blocks_prediction(self):
        r=self.run_stress([Stress("mild")],report={})
        self.assertFalse(r["screen_passed"])
        self.assertEqual(self.calls,[])
