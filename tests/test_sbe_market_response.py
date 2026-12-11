import unittest
from futures_lab.sbe_market_response import observations,summarize
class MarketResponseTests(unittest.TestCase):
    def rows(self):
        return [dict(packet=p,sending_ns=p*10000000,interval_start=0,interval_end=20,endpoint_reconciled=True,security_status="OPEN",bid_ticks=100 if p<5 else 103,ask_ticks=101 if p<5 else 104,bid_levels_5=[(100,300)],ask_levels_5=[(101,10)],summary_buy=50 if p==2 else 1000 if p==4 else 0,summary_sell=0,summary_unknown=0) for p in range(1,21)]
    def test_causal_cutoff_and_outcome(self):
        r=observations(self.rows(),observation_ms=30,horizon_ms=30)[0]
        self.assertEqual((r["signal_packet"],r["entry_packet"],r["exit_packet"]),(3,4,7))
        self.assertEqual(r["delta"],50)
        self.assertEqual(r["pattern"],"stalled_flow")
        self.assertEqual(r["future"],"up")
        self.assertEqual(r["buy_net_brl"],1)
    def test_gap_disallows_crossing(self):
        rows=self.rows()[:7]
        del rows[3]
        self.assertEqual(observations(rows,observation_ms=30,horizon_ms=30),[])
    def test_flat_and_small_sample_reported(self):
        rows=self.rows()
        for r in rows:r.update(bid_ticks=100,ask_ticks=101)
        data=observations(rows,observation_ms=30,horizon_ms=30)
        result=next(x for x in summarize(data) if x["pattern"]==["all"])
        self.assertEqual(result["frequencies"]["flat"],1)
        self.assertTrue(result["small_sample"])
        self.assertLess(result["wilson95_descriptive"]["flat"][0],1)
    def test_unknown_conservative(self):
        rows=self.rows();rows[1]["summary_unknown"]=1
        self.assertEqual(observations(rows,observation_ms=30,horizon_ms=30)[0]["flow"],0)
