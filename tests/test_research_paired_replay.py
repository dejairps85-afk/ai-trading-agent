import unittest
from decimal import Decimal as D
from types import SimpleNamespace
from futures_lab.research_latency import Quote
from futures_lab.research_paired_replay import paired_replay


class PairedReplayTests(unittest.TestCase):
    def setUp(self):
        self.samples=[SimpleNamespace(symbol="WINV26",start_ns=t-1,
            end_ns=t,inputs=(1,)) for t in (110,140)]
        self.quotes=[Quote("WINV26",t+offset,bid,ask,10,10)
            for t in (110,140) for offset,bid,ask in
            ((1,99,100),(12,105,106))]
        self.options=dict(initial_equity=D("100"),max_drawdown=D("50"),
            max_quantity=1,holding_ns=10,latency_ns=1,timeout_ns=0,
            quantity=1,tick_value=D("1"),fee_per_side=D("0.5"),slippage_ticks=1)
        self.policy=dict(min_trades=2,min_improvement=D("1"),max_drawdown=D("20"))

    def replay(self,**changes):
        options=dict(samples=self.samples,quotes=self.quotes,
            champion=("old",lambda _:-1),challenger=("new",lambda _:1),
            dataset_id="synthetic",test_start_ns=100,test_end_ns=200,
            train_end_ns=90,replay_options=self.options,
            comparison_policy=self.policy)
        options.update(changes)
        return paired_replay(**options)

    def test_superior_candidate_after_costs(self):
        r=self.replay()
        self.assertEqual(r["challenger"].net,D("4"))
        self.assertEqual(r["champion"].net,D("-20"))
        self.assertTrue(r["screen_passed"])
        self.assertFalse(r["deployment_approved"])
        self.assertFalse(r["live_approved"])

    def test_risk_halt_blocks_comparison(self):
        r=self.replay(replay_options=dict(self.options,max_drawdown=D("5")))
        self.assertFalse(r["screen_passed"])
        self.assertIn("replay_halted",r["reasons"])

    def test_unclosed_position_blocks_comparison(self):
        r=self.replay(quotes=self.quotes[:-1])
        self.assertFalse(r["screen_passed"])
        self.assertIn("replay_halted",r["reasons"])

    def test_abstention_not_counted_as_trade(self):
        r=self.replay(challenger=("new",lambda _:None))
        self.assertEqual(r["challenger"].trades,0)
        self.assertFalse(r["screen_passed"])

    def test_holdout_and_contract_boundaries(self):
        with self.assertRaises(ValueError):
            self.replay(test_start_ns=110)
        with self.assertRaises(ValueError):
            self.replay(quotes=self.quotes+[Quote("WDOV26",190,99,100,10,10)])
        with self.assertRaises(ValueError):
            self.replay(quotes=self.quotes+[Quote("WINV26",200,99,100,10,10)])
