import unittest
from futures_lab.b3_context_cli import summarize

class ContextCliTests(unittest.TestCase):
    def test_summary_does_not_export_rows(self):
        report=dict(positions=[object()],curves=[{"points":[object(),object()]}],
                    migrations=[],unmatched_positions=[{"symbols":["WINM23"]}],options=None)
        item=dict(report=report,publications=())
        result=summarize({"WIN":item,"WDO":item})
        self.assertEqual(result["WIN"]["positions"],1)
        self.assertEqual(result["WIN"]["settlements"],2)
        self.assertEqual(result["WIN"]["unmatched_positions"],1)
        self.assertFalse(result["training_approved"])
        self.assertFalse(result["WIN"]["publication_time_verified"])
