import unittest
from futures_lab.sbe_scalp_direction import evaluate

class ScalpDirectionTests(unittest.TestCase):
    def rows(self,bids):
        return [dict(packet=i+1,sending_ns=(i+1)*10000000,interval_start=0,interval_end=len(bids),endpoint_reconciled=True,security_status="OPEN",bid_ticks=b,ask_ticks=b+1,bid_levels_5=[(b,300)],ask_levels_5=[(b+1,10)],summary_buy=50 if i==2 else 0,summary_sell=0,summary_unknown=0) for i,b in enumerate(bids)]

    def test_reverse_direction_keeps_signal(self):
        rows=self.rows([100,100,100,100,98,94,94,94,94])
        a=evaluate(rows,persistence_ms=20,horizon_ms=100,target_brl=4,stop_brl=5,flow_min=50)[0]
        b=evaluate(rows,persistence_ms=20,horizon_ms=100,target_brl=4,stop_brl=5,flow_min=50,direction=-1)[0]
        self.assertEqual(a["signal_packet"],b["signal_packet"])
        self.assertEqual(a["entry_packet"],b["entry_packet"])
        self.assertEqual((a["side"],b["side"]),(1,-1))
        self.assertEqual(b["signal_side"],1)
        self.assertEqual(a["exit_reason"],"stop")
        self.assertEqual(b["exit_reason"],"target")
        self.assertEqual(b["net_quote_brl"],4)

    def test_cost_triggers_both_directions(self):
        rows=self.rows([100]*10)
        for direction in (-1,1):
            r=evaluate(rows,persistence_ms=20,horizon_ms=100,target_brl=4,stop_brl=3,slippage_ticks_per_side=1,direction=direction)[0]
            self.assertEqual(r["entry_packet"],r["trigger_packet"])
            self.assertEqual(r["net_quote_brl"],-4)
    def test_invalid_direction(self):
        with self.assertRaises(ValueError):evaluate([],direction=0)
