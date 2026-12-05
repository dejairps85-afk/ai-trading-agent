import unittest
from io import StringIO
from decimal import Decimal
from futures_lab.b3_option_context import read_option_context

class OptionTests(unittest.TestCase):
    def test_missing_underlying_and_exact_values(self):
        h="RptDt;TckrSymb;SctyId;Asst;OptnTp;XprtnDt;UndrlygInstrm;ExrcPric;RefPric;VoltlyVal;DltaVal;DataSts\n"
        row="2023-06-12;WDOF24C005150;200000883289;WDO;Call;2024-01-02;;5150;149.851;14.56;0.4112;I\n"
        r=read_option_context(StringIO(h+row+row))
        self.assertEqual(r["missing_underlying"],1)
        self.assertEqual(r["records"][0]["reported_volatility"],Decimal("14.56"))
        self.assertFalse(r["training_approved"])
        with self.assertRaises(ValueError):
            read_option_context(StringIO(h+row+row.replace("14.56","15.56")))
