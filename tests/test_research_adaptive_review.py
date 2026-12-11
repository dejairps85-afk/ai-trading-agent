import unittest
from dataclasses import replace
from decimal import Decimal as D
from futures_lab.research_learning_gate import Evaluation
from futures_lab.research_adaptive_review import review_adaptive_candidate


class AdaptiveReviewTests(unittest.TestCase):
    def setUp(self):
        self.report=dict(capture_fully_verified=True,provenance_verified=True,
            catalog_verified=True,decoder_verified=True,capture_kind="production",
            date_audit={"date_consistent":True},failures=[],template_compile_errors=[],
            capture_sha256="a"*64,template_sha256="b"*64)
        self.cycle=dict(status="offline_research_completed",candidate=object(),
            research=dict(status="candidate_trained",capture_sha256="a"*64,
                          template_sha256="b"*64))
        dataset="a"*64+":"+"b"*64
        self.champion=Evaluation("old",dataset,100,200,90,20,D("10"),D("5"))
        self.challenger=Evaluation("new",dataset,100,200,90,20,D("20"),D("4"))

    def review(self,cycle=None,report=None,challenger=None):
        return review_adaptive_candidate(
            self.cycle if cycle is None else cycle,
            self.report if report is None else report,self.champion,
            self.challenger if challenger is None else challenger,
            holdout_start_ns=100,review_as_of_ns=200,min_trades=10,
            min_improvement=D("2"),max_drawdown=D("6"))

    def test_superior_candidate_is_review_only(self):
        result=self.review()
        self.assertTrue(result["screen_passed"])
        for key in ("training_approved","deployment_approved","live_approved"):
            self.assertFalse(result[key])

    def test_no_candidate(self):
        self.assertEqual(self.review(cycle={})["status"],"no_candidate")

    def test_capture_mismatch(self):
        with self.assertRaisesRegex(ValueError,"capture mismatch"):
            self.review(report=dict(self.report,capture_sha256="c"*64))

    def test_unverified_capture(self):
        self.assertFalse(self.review(report=dict(self.report,
            provenance_verified=False))["screen_passed"])

    def test_temporal_leakage_rejected(self):
        for changes in (dict(test_start_ns=99),dict(train_end_ns=100),
                        dict(test_end_ns=201)):
            with self.subTest(changes=changes):
                with self.assertRaisesRegex(ValueError,"independent holdout"):
                    self.review(challenger=replace(self.challenger,**changes))

    def test_inferior_candidate_rejected(self):
        self.assertFalse(self.review(challenger=replace(self.challenger,
            net=D("9")))["screen_passed"])
