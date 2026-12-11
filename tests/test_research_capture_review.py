import unittest
from unittest.mock import patch
from futures_lab.research_capture_review import review_capture_samples


class CaptureReviewTests(unittest.TestCase):
    def report(self):
        return dict(capture_fully_verified=True, provenance_verified=True,
                    catalog_verified=True, decoder_verified=True,
                    capture_kind="production", date_audit={"date_consistent": True},
                    failures=[], template_compile_errors={},
                    capture_sha256="a"*64, template_sha256="b"*64)

    @patch("futures_lab.research_capture_review.prepare_samples")
    def test_rejection_does_not_consume_rows(self, prepare):
        def rows():
            raise AssertionError("Rejected rows must not be read")
            yield
        result = review_capture_samples({}, rows())
        self.assertEqual(result["status"], "capture_rejected")
        prepare.assert_not_called()

    @patch("futures_lab.research_capture_review.prepare_samples")
    def test_provenance_mismatch(self, prepare):
        prepare.side_effect = lambda rows, **kw: tuple(rows)
        with self.assertRaises(ValueError):
            review_capture_samples(self.report(), [{"capture_sha256": "c"*64}])

    @patch("futures_lab.research_capture_review.prepare_samples")
    def test_review_does_not_authorize_training(self, prepare):
        report = self.report()
        row = {k: report[k] for k in ("capture_sha256", "template_sha256")}
        prepare.side_effect = lambda rows, **kw: tuple(rows)
        result = review_capture_samples(report, [row])
        self.assertEqual(result["partitions"], (row,))
        self.assertFalse(result["training_approved"])
        self.assertFalse(result["live_approved"])
