import unittest
from unittest.mock import patch
from types import SimpleNamespace
from futures_lab.research_capture_retrain import capture_retrain


class CaptureRetrainTests(unittest.TestCase):
    @patch("futures_lab.research_capture_retrain.retrain_cycle")
    def test_rejected_capture_never_fits(self, fit):
        result = capture_retrain({}, [], symbol="WINV26",
                                 split_options={}, min_samples=2)
        fit.assert_not_called()
        self.assertIsNone(result["candidate"])

    @patch("futures_lab.research_capture_retrain.retrain_cycle")
    @patch("futures_lab.research_capture_retrain.review_capture_samples")
    def test_holdout_is_not_passed_to_fit(self, review, fit):
        train, val, holdout = [SimpleNamespace(symbol="WINV26", id=i)
                               for i in range(3)]
        review.return_value = dict(status="samples_prepared_for_review",
            partitions=dict(train=(train,), validation=(val,), test=(holdout,)))
        fit.return_value = dict(candidate=None, status="insufficient_data")
        result = capture_retrain(
            dict(capture_sha256="a"*64, template_sha256="b"*64), [],
            symbol="WINV26", split_options=dict(validation_start=10, test_start=20),
            min_samples=2)
        self.assertEqual(fit.call_args.args[0], (train, val))
        self.assertEqual(result["holdout_count"], 1)
        self.assertFalse(result["live_approved"])
        self.assertFalse(result["deployment_approved"])

    @patch("futures_lab.research_capture_retrain.retrain_cycle")
    @patch("futures_lab.research_capture_retrain.review_capture_samples")
    def test_mixed_contract_in_any_partition_blocks_fit(self, review, fit):
        for partition in ("train", "validation", "test"):
            with self.subTest(partition=partition):
                parts = {name: (SimpleNamespace(symbol="WINV26"),)
                         for name in ("train", "validation", "test")}
                parts[partition] = (SimpleNamespace(symbol="WDOV26"),)
                review.return_value = dict(status="samples_prepared_for_review",
                                           partitions=parts)
                with self.assertRaisesRegex(ValueError, "Mixed contract"):
                    capture_retrain({}, [], symbol="WINV26",
                                    split_options=dict(validation_start=10,test_start=20),
                                    min_samples=2)
                fit.assert_not_called()

    @patch("futures_lab.research_capture_retrain.retrain_cycle")
    @patch("futures_lab.research_capture_retrain.review_capture_samples")
    def test_frozen_candidate_holdout(self, review, fit):
        train = SimpleNamespace(symbol="WINV26")
        val = SimpleNamespace(symbol="WINV26")
        holdout = tuple(SimpleNamespace(symbol="WINV26", inputs=(i,), target=t)
                        for i, t in enumerate((1, -1, 1, 0)))
        review.return_value = dict(status="samples_prepared_for_review",
            partitions=dict(train=(train,), validation=(val,), test=holdout))
        for directions, expected in (((1, 1, None, 0), (2, 1, 0.5)),
                                     ((None, 0, None, 0), (0, 0, None))):
            with self.subTest(directions=directions):
                candidate = SimpleNamespace(decide=lambda x: SimpleNamespace(
                    direction=directions[x[0]]))
                fit.return_value = dict(candidate=candidate, status="candidate_trained")
                result = capture_retrain(
                    dict(capture_sha256="a"*64, template_sha256="b"*64), [],
                    symbol="WINV26", split_options=dict(validation_start=10, test_start=20),
                    min_samples=2)
                self.assertEqual(fit.call_args.args[0], (train, val))
                self.assertEqual(result["holdout_status"], "evaluated")
                self.assertEqual((result["holdout_signals"], result["holdout_correct"],
                                  result["holdout_directional_accuracy"]), expected)
                self.assertFalse(result["live_approved"])
                self.assertFalse(result["training_approved"])
