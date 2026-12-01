"""Synthetic evaluations only: no capture ingestion, fitting or deployment."""
import unittest
from dataclasses import replace
from decimal import Decimal as D
from futures_lab.research_capture_challenger import compare_capture_models
from futures_lab.research_learning_gate import Evaluation


class ChallengerBoundaryIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.report = dict(capture_fully_verified=True, provenance_verified=True,
            catalog_verified=True, decoder_verified=True, capture_kind="production",
            date_audit={"date_consistent": True}, failures=[], template_compile_errors={},
            capture_sha256="a"*64, template_sha256="b"*64)
        self.champion = Evaluation("champion", "a"*64+":"+"b"*64,
            100, 200, 99, 20, D("10"), D("5"))
        self.candidate = replace(self.champion, model_id="candidate", net=D("12"))
        self.policy = dict(min_trades=20, min_improvement=D("2"), max_drawdown=D("5"))

    def compare(self, report=None, candidate=None):
        return compare_capture_models(self.report if report is None else report,
            self.champion, self.candidate if candidate is None else candidate, **self.policy)

    def test_exact_thresholds_and_one_step_failures(self):
        self.assertTrue(self.compare()["screen_passed"])
        for changes, reason in ((dict(net=D("11.99")), "insufficient_improvement"),
                                (dict(drawdown=D("5.01")), "excess_drawdown"),
                                (dict(trades=19), "insufficient_trades")):
            with self.subTest(reason=reason):
                result = self.compare(candidate=replace(self.candidate, **changes))
                self.assertFalse(result["screen_passed"])
                self.assertIn(reason, result["reasons"])
                for key in ("training_approved", "deployment_approved", "live_approved"):
                    self.assertIs(result[key], False)

    def test_truthy_flags_and_missing_provenance_fail_closed(self):
        for field in ("capture_fully_verified", "provenance_verified",
                      "catalog_verified", "decoder_verified"):
            for value in (1, "true", None):
                with self.subTest(field=field, value=value):
                    report = dict(self.report, **{field: value})
                    result = self.compare(report=report)
                    self.assertIs(result["screen_passed"], False)
                    self.assertIs(result["training_approved"], False)
                    self.assertIs(result["deployment_approved"], False)
                    self.assertIs(result["live_approved"], False)
            report = dict(self.report)
            del report[field]
            self.assertFalse(self.compare(report=report)["screen_passed"])

    def test_nonfinite_metrics_and_same_model_rejected(self):
        for changes in (dict(net=D("NaN")), dict(drawdown=D("Infinity")),
                        dict(model_id="champion")):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.compare(candidate=replace(self.candidate, **changes))
