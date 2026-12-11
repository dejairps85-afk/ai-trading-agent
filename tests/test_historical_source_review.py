import unittest
from futures_lab.historical_source_review import review_source

class HistoricalSourceReviewTests(unittest.TestCase):
    def manifest(self):
        return dict(symbol="WINZ26",session_date="2026-12-03",sha256="a"*64,
                    usage_authorized=True,session_verified=True,contract_verified=True,
                    schema_verified=True,timestamp_verified=True,integrity_verified=True,
                    data_kind="trade_ticks",aggressor_mapping_verified=True,trade_identity_verified=True)

    def test_ticks_not_book(self):
        r=review_source(self.manifest())
        self.assertTrue(r["eligible_for_trade_flow_review"])
        self.assertFalse(r["eligible_for_depth_review"])
        self.assertFalse(r["training_approved"])

    def test_duplicates_and_reused_date(self):
        r=review_source(self.manifest(),known_digests=["a"*64],development_dates=["2026-12-03"])
        self.assertIn("duplicate_source",r["reasons"])
        self.assertIn("development_session_reused",r["reasons"])
        self.assertFalse(r["eligible_for_source_review"])

    def test_unlicensed_or_continuous_symbol(self):
        m=self.manifest();m.update(symbol="WINFUT",usage_authorized=False)
        self.assertFalse(review_source(m)["eligible_for_source_review"])

    def test_depth_requires_reconciliation(self):
        m=self.manifest();m.update(data_kind="market_by_order",book_sequence_verified=True,snapshot_reconciled=True)
        self.assertTrue(review_source(m)["eligible_for_depth_review"])
        m["snapshot_reconciled"]=False
        self.assertFalse(review_source(m)["eligible_for_depth_review"])
