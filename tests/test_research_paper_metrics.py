import unittest
from fractions import Fraction
from futures_lab.research_paper_metrics import paper_metrics

class PaperMetricsTests(unittest.TestCase):
    def test_metrics(self):
        m=paper_metrics([200,-100,-150,300,0],initial_equity_cents=1000)
        self.assertEqual(m['net_cents'],250)
        self.assertEqual(m['win_rate'],Fraction(2,5))
        self.assertEqual(m['profit_factor'],2)
        self.assertEqual(m['expectancy_cents'],50)
        self.assertEqual(m['max_realized_drawdown_cents'],250)
        self.assertEqual(m['max_realized_drawdown_fraction'],Fraction(250,1200))
        self.assertEqual(m['payoff_ratio'],2)
        self.assertFalse(m['live_approved'])

    def test_empty_and_losses(self):
        self.assertIsNone(paper_metrics([],initial_equity_cents=1000)['win_rate'])
        self.assertIsNone(paper_metrics([10],initial_equity_cents=1000)['profit_factor'])
        self.assertEqual(paper_metrics([-100],initial_equity_cents=1000)['profit_factor'],0)
        with self.assertRaises(ValueError):
            paper_metrics([1.5],initial_equity_cents=1000)
