import unittest
from futures_lab.umdf_catalog_builder import CatalogBuilder
from futures_lab.umdf_instrument_evidence import InstrumentEvidence


def fragment(total, last, *pairs):
    return {"TotNoRelatedSym": total, "LastFragment": last,
            "RelatedSym": [{"SecurityID": sid, "Symbol": symbol}
                           for sid, symbol in pairs]}


class CatalogSafetyRegression(unittest.TestCase):
    def test_partial_catalog_cannot_resolve(self):
        builder = CatalogBuilder()
        builder.ingest(fragment(2, "N", (1, "WINV26")))
        with self.assertRaises(RuntimeError):
            builder.resolve(1)
        builder.ingest(fragment(2, "Y", (2, "WDOV26")))
        self.assertEqual(builder.resolve(1).symbol, "WINV26")
        self.assertEqual(builder.resolve(2).symbol, "WDOV26")

    def test_conflict_invalidates_catalog(self):
        builder = CatalogBuilder()
        builder.ingest(fragment(2, "N", (1, "WINV26")))
        with self.assertRaises(ValueError):
            builder.ingest(fragment(2, "Y", (1, "WDOV26")))
        with self.assertRaises(RuntimeError):
            builder.resolve(1)

    def test_activity_alone_does_not_identify_contract(self):
        evidence = InstrumentEvidence()
        evidence.ingest(1, 158, {"MDEntries": [
            {"SecurityID": 100000028746, "MDEntryType": "2"},
            {"SecurityID": 200000116388, "MDEntryType": "2"}]})
        report = evidence.report()
        self.assertEqual(report["targets"], [])
        self.assertEqual(report["unknown_entries"], 2)
        self.assertFalse(report["training_approved"])


if __name__ == "__main__":
    unittest.main()
