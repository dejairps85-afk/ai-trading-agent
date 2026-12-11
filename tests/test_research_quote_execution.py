import unittest
from futures_lab.research_quote_execution import quote_crossing

class QuoteExecutionTest(unittest.TestCase):
    def test_crossing(self):
        q=[(10,100,101),(11,101,102),(20,104,105),(21,103,104)]
        self.assertEqual(quote_crossing(q,10,20,1)["gross_ticks"],1)
        self.assertEqual(quote_crossing(q,10,20,-1)["gross_ticks"],-3)
        self.assertIsNone(quote_crossing(q,10,21,1))
    def test_invalid(self):
        with self.assertRaises(ValueError):
            quote_crossing([(10,100,100)],9,20,1)
