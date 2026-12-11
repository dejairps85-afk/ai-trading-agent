import unittest
from futures_lab.research_capture_gate import screen_capture


class CaptureGateTests(unittest.TestCase):
    def valid_report(self):
        return dict(capture_fully_verified=True, provenance_verified=True,
                    catalog_verified=True, decoder_verified=True,
                    capture_kind="production", date_audit={"date_consistent": True},
                    failures=[], template_compile_errors={},
                    capture_sha256="a"*64, template_sha256="b"*64)

    def test_review_is_not_training_authorization(self):
        result = screen_capture(self.valid_report())
        self.assertTrue(result["eligible_for_review"])
        self.assertFalse(result["training_approved"])
        self.assertFalse(result["live_approved"])

    def test_missing_evidence_fails_closed(self):
        for field in self.valid_report():
            with self.subTest(field=field):
                report = self.valid_report()
                del report[field]
                self.assertFalse(screen_capture(report)["eligible_for_review"])

    def test_recovered_capture_quarantined(self):
        report = self.valid_report()
        report.update(capture_fully_verified=False, capture_kind="unknown",
                      date_audit={"date_consistent": False})
        result = screen_capture(report)
        self.assertFalse(result["eligible_for_review"])
        self.assertIn("date_consistency", result["reasons"])

    def test_nonempty_errors_rejected(self):
        for field in ("failures", "template_compile_errors"):
            report = self.valid_report()
            report[field] = {"error": "decode failure"}
            self.assertFalse(screen_capture(report)["eligible_for_review"])


if __name__ == "__main__":
    unittest.main()
