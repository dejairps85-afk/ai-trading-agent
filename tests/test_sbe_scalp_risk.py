import unittest
from futures_lab.sbe_scalp_risk import summarize

class ScalpRiskTests(unittest.TestCase):
    def row(self,p,n):
        return dict(signal_packet=p,entry_packet=p+1,trigger_packet=p+2,exit_packet=p+3,status="completed",net_quote_brl=n,exit_reason="target" if n>0 else "stop",target_realized=n>0,training_approved=False,live_approved=False,executable_pnl=False)

    def test_drawdown_and_profit_factor(self):
        out=summarize([self.row(1,4),self.row(5,-3),self.row(9,-5),self.row(13,10)])
        self.assertEqual(out["net_quote_brl"],6)
        self.assertEqual(out["observed_max_drawdown_brl"],8)
        self.assertEqual(out["profit_factor"],"7/4")
        self.assertEqual(out["longest_loss_streak"],2)

    def test_censored_not_zero_profit_trade(self):
        out=summarize([self.row(1,4),dict(signal_packet=5,status="censored_exit")])
        self.assertEqual(out["completed"],1)
        self.assertEqual(out["censored"],1)
        self.assertEqual(out["win_rate"],"1")

    def test_overlaps_rejected(self):
        with self.assertRaises(ValueError):summarize([self.row(1,4),self.row(3,-3)])

    def test_empty_baseline(self):
        out=summarize([])
        self.assertIsNone(out["profit_factor"])
        self.assertIsNone(out["win_rate"])
        self.assertEqual(out["net_quote_brl"],0)
