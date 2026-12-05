"""Optional acceptance test against user-supplied archives, never committed."""
import os
import unittest
from pathlib import Path
from futures_lab.b3_context_examples import audit_examples
from futures_lab.b3_context_cli import summarize

class OriginalArchiveTests(unittest.TestCase):
    def test_original_archives(self):
        directory=os.environ.get("B3_EXAMPLE_ARCHIVES")
        if not directory:
            self.skipTest("Set B3_EXAMPLE_ARCHIVES to directory containing original ZIPs")
        root=Path(directory)
        result=summarize(audit_examples(root/"Equities.zip",root/"Currency.zip"))
        for family,positions,settlements,options in (("WIN",3,11,0),("WDO",7,12,344)):
            r=result[family]
            self.assertEqual(r["positions"],positions)
            self.assertEqual(r["settlements"],settlements)
            self.assertEqual(r["options"],options)
            self.assertEqual(r["migration_reports"],0)
            self.assertEqual(r["unmatched_positions"],positions)
            self.assertFalse(r["publication_time_verified"])
        self.assertEqual(result["WDO"]["missing_underlying"],211)
        self.assertFalse(result["training_approved"])
