import unittest
from datetime import date
from futures_lab.sbe_audit_review import review_audit


class SBEAuditReviewTests(unittest.TestCase):
    def sample(self):
        raw = (date(2025, 4, 8) - date(1970, 1, 1)).days
        return {"prefix_samples": [{
            "member": "20250408_feed.pcap", "packets_sampled": 100,
            "valid_sbe_packets": 100, "capture_dates": {"2026-10-14": 100},
            "sending_dates": {"2026-10-14": 100},
            "raw_trade_date_counts": {f"53:{raw}": 9, f"56:{raw}": 6},
            "transaction_date_counts": {"53:2025-04-08": 9},
            "candidate_trade_date_counts": {f"WINJ25:53:{raw}": 4},
            "errors": {}, "field_errors": {},
        }]}

    def test_replay_evidence_preserved_without_approval(self):
        report = review_audit(self.sample())
        sample = report["samples"][0]
        self.assertEqual(sample["trade_message_dates"], {"2025-04-08": 9})
        self.assertEqual(sample["statistics_message_dates"], {"2025-04-08": 6})
        self.assertEqual(sample["candidate_contract_message_dates"],
                         {"WINJ25": {"53": {"2025-04-08": 4}}})
        self.assertIn("filename_clock_disagreement", sample["reasons"])
        self.assertFalse(report["training_approved"])
        self.assertFalse(report["independent_session_verified"])

    def test_prior_date_rejected(self):
        sample = review_audit(self.sample(), ["2025-04-08"])["samples"][0]
        self.assertIn("previous_trade_date_observed", sample["reasons"])

    def test_missing_and_invalid_evidence(self):
        data = self.sample()
        data["prefix_samples"][0].update(raw_trade_date_counts={"53:65535": 2},
                                         candidate_trade_date_counts={},
                                         valid_sbe_packets=99)
        reasons = review_audit(data)["samples"][0]["reasons"]
        for reason in ("no_trade_date_evidence", "invalid_date_evidence",
                       "incomplete_packet_validation", "no_candidate_contract_trade_date_evidence"):
            self.assertIn(reason, reasons)

    def test_no_sample_no_approval(self):
        result = review_audit({"error": "timeout"})
        self.assertEqual(result["samples"], [])
        self.assertEqual(result["audit_error"], "timeout")
        self.assertFalse(result["live_approved"])


if __name__ == "__main__":
    unittest.main()
