import unittest
from futures_lab.sbe_session_gate import screen_session


class SBESessionGateTests(unittest.TestCase):
    def test_observed_capture_is_quarantined(self):
        result = screen_session("20250408_MBO_072_DRV_Incremental_FeedA.pcap",
                                ["2026-10-14"], ["2026-10-14"], ["2026-10-15"])
        self.assertFalse(result["eligible_for_independent_review"])
        self.assertIn("filename_clock_disagreement", result["reasons"])
        self.assertIn("exchange_session_unverified_or_inconsistent", result["reasons"])

    def test_agreement_alone_does_not_prove_session(self):
        result = screen_session("20261014_feed.pcap", ["2026-10-14"], ["2026-10-14"])
        self.assertFalse(result["eligible_for_independent_review"])

    def test_proven_new_session_only_eligible_for_review(self):
        args = dict(member="20261014_feed.pcap", capture_dates=["2026-10-14"],
                    sending_dates=["2026-10-14"], verified_exchange_date="2026-10-14",
                    production_verified=True, full_capture_verified=True, catalog_verified=True)
        result = screen_session(**args)
        self.assertTrue(result["eligible_for_independent_review"])
        self.assertFalse(result["training_approved"])
        self.assertFalse(result["live_approved"])
        reused = screen_session(**args, prior_dates=["2026-10-14"])
        self.assertIn("reused_session", reused["reasons"])
        self.assertFalse(reused["eligible_for_independent_review"])
        for key in ("production_verified", "full_capture_verified", "catalog_verified"):
            self.assertFalse(screen_session(**dict(args, **{key: False}))["eligible_for_independent_review"])

    def test_invalid_or_multiple_dates(self):
        for dates in ([], ["2026-02-30"], ["2026-10-14", "2026-10-15"]):
            result = screen_session("20261014_feed.pcap", dates, ["2026-10-14"])
            self.assertIn("capture_date_ambiguous", result["reasons"])
            self.assertFalse(result["eligible_for_independent_review"])


if __name__ == "__main__":
    unittest.main()
