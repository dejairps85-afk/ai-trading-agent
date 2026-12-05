import unittest
from dataclasses import replace
from decimal import Decimal
from futures_lab.research_capture_challenger import compare_capture_models
from futures_lab.research_learning_gate import Evaluation


class CaptureChallengerTests(unittest.TestCase):
    def setUp(self):
        self.report = dict(capture_fully_verified=True, provenance_verified=True,
            catalog_verified=True, decoder_verified=True, capture_kind="production",
            date_audit={"date_consistent": True}, failures=[], template_compile_errors={},
            capture_sha256="a"*64, template_sha256="b"*64)
        dataset = "a"*64 + ":" + "b"*64
        self.champion = Evaluation("champion", dataset, 100, 200, 90, 30,
                                   Decimal("100"), Decimal("20"))
        self.challenger = replace(self.champion, model_id="challenger", net=Decimal("120"))
        self.policy = dict(min_trades=20, min_improvement=Decimal("10"),
                           max_drawdown=Decimal("25"))

    def compare(self, candidate=None):
        return compare_capture_models(self.report, self.champion,
            candidate if candidate is not None else self.challenger, **self.policy)

    def test_superior_candidate_is_review_only(self):
        result = self.compare()
        self.assertTrue(result["screen_passed"])
        for key in ("training_approved", "deployment_approved", "live_approved"):
            self.assertFalse(result[key])

    def test_inferior_or_risky_candidate(self):
        for changes in (dict(net=Decimal("90")), dict(drawdown=Decimal("21")), dict(trades=19)):
            with self.subTest(changes=changes):
                self.assertFalse(self.compare(replace(self.challenger, **changes))["screen_passed"])

    def test_unverified_capture_short_circuits(self):
        self.report["decoder_verified"] = False
        result = compare_capture_models(self.report, None, None, **self.policy)
        self.assertFalse(result["screen_passed"])
        self.assertFalse(result["live_approved"])

    def test_incompatible_evaluation(self):
        for changes in (dict(dataset_id="other"), dict(test_end_ns=201), dict(train_end_ns=100)):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.compare(replace(self.challenger, **changes))

    def test_every_capture_gate_failure_blocks_even_superior_candidate(self):
        invalid = {
            "capture_fully_verified": False, "provenance_verified": False,
            "catalog_verified": False, "decoder_verified": False,
            "capture_kind": "certification", "date_audit": {"date_consistent": False},
            "failures": ["sequence gap"], "template_compile_errors": {"156": "error"},
            "capture_sha256": "invalid", "template_sha256": "invalid",
        }
        for field, value in invalid.items():
            with self.subTest(field=field):
                report = dict(self.report, **{field: value})
                result = compare_capture_models(report, self.champion,
                                                self.challenger, **self.policy)
                for key in ("eligible_for_review", "screen_passed",
                            "training_approved", "deployment_approved", "live_approved"):
                    self.assertFalse(result[key])

    def test_changed_capture_or_template_cannot_reuse_evaluations(self):
        for field in ("capture_sha256", "template_sha256"):
            with self.subTest(field=field):
                report = dict(self.report, **{field: "c"*64})
                with self.assertRaises(ValueError):
                    compare_capture_models(report, self.champion,
                                           self.challenger, **self.policy)
