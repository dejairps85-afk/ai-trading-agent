import unittest
from futures_lab.sbe_large_level_time import evaluate

class LargeLevelTimeTests(unittest.TestCase):
    def rows(self):
        return [dict(packet=p,sending_ns=p*10000000,interval_start=0,interval_end=30,endpoint_reconciled=True,security_status="OPEN",bid_ticks=100,ask_ticks=101,bid_levels_5=[(100,300)],ask_levels_5=[(101,10)]) for p in range(1,31)]

    def test_persistence_latency_and_nonoverlap(self):
        out=evaluate(self.rows(),threshold=250,persistence_ms=20,horizon_ms=40,latency_ms=10)
        self.assertEqual((out[0]["signal_packet"],out[0]["entry_packet"],out[0]["exit_packet"]),(3,4,8))
        self.assertEqual(out[0]["net_quote_brl"],-2)
        self.assertEqual(out[0]["net_quote_brl_one_tick_slippage"],-4)
        self.assertGreater(out[1]["signal_packet"],out[0]["exit_packet"])
        self.assertFalse(out[0]["training_approved"])

    def test_500_threshold_and_two_sided_block(self):
        self.assertEqual(evaluate(self.rows(),threshold=500,persistence_ms=20,horizon_ms=40),[])
        rows=self.rows()
        for r in rows:r["ask_levels_5"]=[(101,300)]
        self.assertEqual(evaluate(rows,persistence_ms=20,horizon_ms=40),[])

    def test_gap_resets_persistence(self):
        rows=[r for r in self.rows() if r["packet"]!=2]
        out=evaluate(rows,persistence_ms=20,horizon_ms=40)
        self.assertEqual(out[0]["signal_packet"],5)

    def test_price_change_resets_persistence(self):
        rows=self.rows()
        rows[1]["bid_levels_5"]=[(99,300)]
        out=evaluate(rows,persistence_ms=20,horizon_ms=40)
        self.assertEqual(out[0]["signal_packet"],5)
