import unittest
from futures_lab.umdf_internal_dates import InternalDates

class InternalDatesTests(unittest.TestCase):
    def test_ranges_and_missing(self):
        dates=InternalDates()
        dates.ingest(1,158,{"SendingTime":20,"TradeDate":20250408,"MDEntries":[{"MDEntryDate":20250408},{}]})
        dates.ingest(2,158,{"SendingTime":10,"MDEntries":[]})
        dates.ingest(3,144,{})
        report=dates.report()
        self.assertEqual(report["sending_ranges"],{158:(10,20)})
        self.assertEqual(report["trade_dates"],{20250408:1})
        self.assertEqual(report["entry_dates"],{20250408:1})
        self.assertEqual(report["missing"],{"TradeDate":1,"MDEntryDate":1})
        self.assertFalse(report["training_approved"])

    def test_invalid_date(self):
        dates=InternalDates()
        with self.assertRaises(ValueError):
            dates.ingest(1,158,{"SendingTime":10,"TradeDate":"20250408","MDEntries":[]})

    def test_distinct_limit(self):
        dates=InternalDates()
        for i in range(366):
            dates.ingest(i,158,{"SendingTime":i,"TradeDate":i,"MDEntries":[]})
        with self.assertRaises(ValueError):
            dates.ingest(366,158,{"SendingTime":366,"TradeDate":366,"MDEntries":[]})
