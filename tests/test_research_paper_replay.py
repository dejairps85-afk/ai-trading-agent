import unittest
from futures_lab.research_paper_replay import replay

class ReplayTests(unittest.TestCase):
    def run_replay(self,events):
        return replay(events,initial_equity_cents=1000000,tick_value_cents=100,
            cost_cents=200,stop_ticks=5,gain_ticks=20,breakeven_trigger=5,
            trailing_trigger=10,trailing_offset=4,daily_loss_limit_cents=15000)

    def test_causal_fill(self):
        events=[(1,90,91,'buy_candidate',True),(2,100,101,'flat',True),
                (3,123,124,'flat',True)]
        result=self.run_replay(events)
        self.assertEqual(result['history'][0]['entry_sequence'],2)
        self.assertEqual(result['history'][0]['exit_sequence'],3)
        self.assertEqual(result['metrics']['net_cents'],1800)
        self.assertFalse(result['open_position'])
        self.assertFalse(result['live_approved'])
        self.assertTrue(self.run_replay(events[:2])['open_position'])
        self.assertTrue(self.run_replay(events[:1])['unfilled_signal'])
        with self.assertRaises(ValueError):
            self.run_replay([events[0],events[2]])
