import unittest
from decimal import Decimal as D
from futures_lab.research_execution import Result
from futures_lab.research_financial_report import financial_report

class FinancialReportTests(unittest.TestCase):
    def replay(self):
        return dict(mode="PAPER_ONLY",reports=(
            dict(status="closed",result=Result(D(12),D(1),D(1),D(10))),
            dict(status="closed",result=Result(D(-3),D(1),D(1),D(-5))),
            dict(status="abstained")),realized_equity=D(105),realized_drawdown=D(5),halt=None)
    def test_metrics(self):
        r=financial_report(self.replay(),initial_equity=D(100))
        self.assertEqual(r["performance"].profit_factor,D(2))
        self.assertEqual(r["performance"].expectancy,D("2.5"))
        self.assertEqual(r["net"],D(5))
        self.assertEqual(r["fees"],D(2))
    def test_mismatch(self):
        r=self.replay()
        r["realized_equity"]=D(106)
        with self.assertRaises(ValueError):
            financial_report(r,initial_equity=D(100))
    def test_unresolved(self):
        r=dict(mode="PAPER_ONLY",reports=({"status":"unclosed"},),realized_equity=D(100),realized_drawdown=D(0),halt="unresolved_position")
        report=financial_report(r,initial_equity=D(100))
        self.assertTrue(report["unresolved_position"])
        self.assertIsNone(report["performance"])
    def test_drawdown_mismatch(self):
        r=self.replay()
        r["realized_drawdown"]=D(0)
        with self.assertRaises(ValueError):
            financial_report(r,initial_equity=D(100))
