import unittest
from decimal import Decimal as D
from types import SimpleNamespace
from futures_lab.research_financial_gate import FinancialPolicy, qualify_financial

class FinancialGateTests(unittest.TestCase):
    def report(self, **changes):
        p = SimpleNamespace(trades=100, net=D(50), expectancy=D(".5"),
                            max_drawdown=D(10), profit_factor=D("1.5"))
        return dict(mode="PAPER_ONLY", training_approved=False,
                    performance=p, unresolved_position=False, halt=False) | changes

    def run_gate(self, adverse):
        return qualify_financial(dict(mode="PAPER_ONLY", training_approved=False,
            scenarios={"base":self.report(), "adverse":adverse}),
            policy=FinancialPolicy(50,D(20),D("1.2")),
            required_scenarios=("base","adverse"))

    def test_pass_never_authorizes_live(self):
        result=self.run_gate(self.report())
        self.assertTrue(result["screen_passed"])
        self.assertFalse(result["live_approved"])
        self.assertFalse(result["training_approved"])

    def test_no_trades(self):
        result=self.run_gate(self.report(performance=None))
        self.assertFalse(result["screen_passed"])
        self.assertIn("insufficient_trades",result["reasons"]["adverse"])

    def test_adverse_losses(self):
        report=self.report()
        report["performance"].net=D(-5)
        report["performance"].max_drawdown=D(21)
        result=self.run_gate(report)
        self.assertFalse(result["screen_passed"])
        self.assertIn("nonpositive_expectancy",result["reasons"]["adverse"])
        self.assertIn("drawdown_limit",result["reasons"]["adverse"])

    def test_unresolved_and_halt(self):
        result=self.run_gate(self.report(unresolved_position=True,halt=True))
        self.assertEqual(result["reasons"]["adverse"],("unresolved_position","risk_halt"))

    def test_missing_profit_factor(self):
        report=self.report()
        report["performance"].profit_factor=None
        self.assertFalse(self.run_gate(report)["screen_passed"])

    def test_live_rejected(self):
        with self.assertRaises(ValueError):
            self.run_gate(self.report(mode="LIVE"))
