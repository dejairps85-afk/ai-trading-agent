import unittest
from futures_lab.sbe_scalp_targets import evaluate

class ScalpTargetTests(unittest.TestCase):
    def rows(self, bids):
        return [dict(packet=i+1,sending_ns=(i+1)*10000000,interval_start=0,interval_end=len(bids),endpoint_reconciled=True,security_status="OPEN",bid_ticks=b,ask_ticks=b+1,bid_levels_5=[(b,300)],ask_levels_5=[(b+1,10)],summary_buy=0,summary_sell=0,summary_unknown=0) for i,b in enumerate(bids)]

    def test_net_target_first_crossing_and_delayed_exit(self):
        rows=self.rows([100,100,100,100,103,106,104,104,104])
        r=evaluate(rows,persistence_ms=20,horizon_ms=100,target_brl=4,stop_brl=5)[0]
        self.assertEqual((r['entry_packet'],r['trigger_packet'],r['exit_packet']),(4,6,7))
        self.assertEqual(r['exit_reason'],'target')
        self.assertEqual(r['net_quote_brl'],2)
        self.assertFalse(r['target_realized'])

    def test_gross_target(self):
        rows=self.rows([100,100,100,100,105,105,105,105])
        r=evaluate(rows,persistence_ms=20,horizon_ms=100,target_brl=4,stop_brl=5,target_basis='gross')[0]
        self.assertEqual(r['exit_reason'],'target')
        self.assertEqual(r['net_quote_brl'],3)

    def test_stop_and_slippage(self):
        rows=self.rows([100,100,100,100,98,97,97,97])
        r=evaluate(rows,persistence_ms=20,horizon_ms=100,target_brl=4,stop_brl=5,slippage_ticks_per_side=1)[0]
        self.assertEqual(r['exit_reason'],'stop')
        self.assertEqual(r['net_quote_brl'],-7)
        self.assertFalse(r['fills_verified'])

    def test_timeout_and_censoring(self):
        rows=self.rows([100]*12)
        r=evaluate(rows,persistence_ms=20,horizon_ms=20,target_brl=4,stop_brl=5)[0]
        self.assertEqual(r['exit_reason'],'timeout')
        self.assertEqual(r['exit_packet'],7)
        r=evaluate(rows[:5],persistence_ms=20,horizon_ms=100,target_brl=4,stop_brl=5)[0]
        self.assertEqual(r['status'],'censored_exit')
        self.assertNotIn('net_quote_brl',r)
