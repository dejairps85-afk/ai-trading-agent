import unittest
from futures_lab.umdf_instrument_evidence import InstrumentEvidence

class InstrumentEvidenceTests(unittest.TestCase):
    def test_partial_inventory(self):
        e=InstrumentEvidence()
        e.ingest(1,158,{"MDEntries":[{"SecurityID":1},{"SecurityID":2},{}]})
        e.ingest(2,156,{"RelatedSym":[{"SecurityID":1,"Symbol":"WINZ26"},{"SecurityID":3,"Symbol":"WDOX26"}]})
        e.ingest(3,158,{"MDEntries":[{"SecurityID":1}]})
        r=e.report()
        self.assertEqual(r["targets"],[{"security_id":1,"symbol":"WINZ26","entries":2},{"security_id":3,"symbol":"WDOX26","entries":0}])
        self.assertEqual(r["unknown_entries"],1)
        self.assertEqual(r["missing_id"],1)
        self.assertFalse(r["training_approved"])

    def test_conflict(self):
        e=InstrumentEvidence()
        e.ingest(1,156,{"RelatedSym":[{"SecurityID":1,"Symbol":"WINZ26"}]})
        with self.assertRaisesRegex(ValueError,"Conflicting"):
            e.ingest(2,156,{"RelatedSym":[{"SecurityID":1,"Symbol":"WDOX26"}]})

    def test_raw_types(self):
        e=InstrumentEvidence()
        e.ingest(1,158,{"MDEntries":[{"SecurityID":1,"MDEntryType":"2"},{"SecurityID":1,"MDEntryType":"2"},{"SecurityID":1,"MDEntryType":"0"},{"SecurityID":1}]})
        e.ingest(2,156,{"RelatedSym":[{"SecurityID":1,"Symbol":"WINZ26"}]})
        self.assertEqual(e.report()["target_entry_types"][1],[{"entry_type":"2","count":2},{"entry_type":"0","count":1},{"entry_type":None,"count":1}])
