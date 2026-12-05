import unittest
from io import StringIO
from futures_lab.b3_context_report import context_report

class ContextReportTests(unittest.TestCase):
    def report(self,day,sid=42):
        p="RptDt;TckrSymb;SctyId;OpnIntrst;VartnOpnIntrst;DataSts\n2023-06-09;WINM23;42;100;-2;I\n"
        s="RptDt;TckrSymb;SctyId;XprtnDt;AdjstdQt;PrvsAdjstdQt;DataSts;AdjstdQtStin\n"
        s+=f"{day};WINM23;{sid};2023-06-14;117532;117000;I;F\n"
        return context_report(family="WIN",positions_stream=StringIO(p),settlements_stream=StringIO(s))
    def test_same_date_identity(self):
        r=self.report("2023-06-09")
        self.assertEqual(len(r["migrations"]),1)
        self.assertEqual(len(r["curves"]),1)
        self.assertFalse(r["as_of_features_available"])
        self.assertFalse(r["training_approved"])
    def test_no_future_or_wrong_identity(self):
        for day,sid in [("2023-06-12",42),("2023-06-09",43)]:
            r=self.report(day,sid)
            self.assertEqual(r["migrations"],())
            self.assertEqual(r["unmatched_positions"][0]["symbols"],("WINM23",))
