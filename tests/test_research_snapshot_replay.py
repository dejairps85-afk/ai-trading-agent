import unittest
from futures_lab.research_snapshot_replay import signal_events,replay_snapshots

class SnapshotReplayTests(unittest.TestCase):
    def test_causal_signals(self):
        w=[(i,[('b','bid',100+i,90),('a','ask',101+i,10)],'buy',10,100+i,False) for i in range(50)]
        events=list(signal_events(w))
        self.assertTrue(all(e[3]=='flat' for e in events[:19]))
        self.assertEqual(events[19][3],'buy_candidate')
        self.assertEqual(list(signal_events(w[:25])),events[:25])
        result=replay_snapshots(w,initial_equity_cents=1000000,tick_value_cents=100,
            cost_cents=200,stop_ticks=5,gain_ticks=10,breakeven_trigger=5,
            trailing_trigger=8,trailing_offset=4,daily_loss_limit_cents=15000)
        self.assertEqual(result['history'][0]['entry_sequence'],20)
        self.assertFalse(result['live_approved'])
        with self.assertRaises(ValueError):
            list(signal_events([w[0],w[2]]))
