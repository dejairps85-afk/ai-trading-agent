import unittest
from unittest.mock import patch
from futures_lab.b3_context_examples import audit_examples

class ExampleTests(unittest.TestCase):
    @patch("futures_lab.b3_context_examples.audit_context_archive")
    def test_manifest(self,audit):
        audit.side_effect=[{"report":"win"},{"report":"wdo"}]
        r=audit_examples("equities.zip","currency.zip")
        self.assertEqual(r["WIN"]["report"],"win")
        self.assertEqual(r["WDO"]["report"],"wdo")
        self.assertFalse(r["training_approved"])
        self.assertEqual(audit.call_args_list[0].kwargs["family"],"WIN")
        self.assertEqual(audit.call_args_list[1].kwargs["options_member"],"Currency/ReferencePrice/Currency_ReferencePriceFile_20230612_3.csv")
