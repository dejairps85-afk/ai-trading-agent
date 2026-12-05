import unittest
from io import StringIO
from futures_lab.b3_context_csv import read_open_positions

HEADER="RptDt;TckrSymb;SctyId;OpnIntrst;VartnOpnIntrst;DataSts\n"
class ContextTests(unittest.TestCase):
    def test_family_and_duplicates(self):
        row="2023-06-09;WDON23;42;734246;75637;I\n"
        r=read_open_positions(StringIO(HEADER+row+row+"2023-06-09;WINM23;43;100;-2;I\n"),family="WDO")
        self.assertEqual(len(r["records"]),1)
        self.assertEqual(r["records"][0].change,75637)
        self.assertFalse(r["training_approved"])
        self.assertFalse(r["publication_time_verified"])
    def test_conflict(self):
        with self.assertRaises(ValueError):
            read_open_positions(StringIO(HEADER+"2023-06-09;WINM23;43;100;-2;I\n2023-06-09;WINM23;43;101;-2;N\n"),family="WIN")
