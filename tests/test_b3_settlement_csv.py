import unittest
from io import StringIO
from decimal import Decimal
from futures_lab.b3_settlement_csv import read_settlements

class SettlementTests(unittest.TestCase):
    def test_decimal_and_revision(self):
        h="RptDt;TckrSymb;SctyId;XprtnDt;AdjstdQt;PrvsAdjstdQt;DataSts;AdjstdQtStin\n"
        row="2023-06-12;WDOF24;100000179476;2024-01-02;5018.205;5024.471;I;F\n"
        r=read_settlements(StringIO(h+row+row),family="WDO")
        self.assertEqual(len(r["records"]),1)
        self.assertEqual(r["records"][0]["settlement"],Decimal("5018.205"))
        self.assertFalse(r["training_approved"])
        with self.assertRaises(ValueError):
            read_settlements(StringIO(h+row+row.replace(";I;F",";N;F")),family="WDO")
