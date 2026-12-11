import unittest
from futures_lab.sbe_level_flow_time import evaluate

class LevelFlowTimeTests(unittest.TestCase):
    def rows(self):
        return [dict(packet=p,sending_ns=p*10000000,interval_start=0,interval_end=30,endpoint_reconciled=True,security_status="OPEN",bid_ticks=100,ask_ticks=101,bid_levels_5=[(100,300)],ask_levels_5=[(101,10)],summary_buy=0,summary_sell=0,summary_unknown=0) for p in range(1,31)]

    def test_requires_observed_aggression(self):
        rows=self.rows()
        self.assertEqual(evaluate(rows,flow_min=50,persistence_ms=20,horizon_ms=40),[])
        rows[4]['summary_buy']=50
        out=evaluate(rows,flow_min=50,persistence_ms=20,horizon_ms=40)
        self.assertEqual(out[0]['signal_packet'],5)
        self.assertEqual(out[0]['observed_summary_buy'],50)
        self.assertFalse(out[0]['training_approved'])

    def test_unknown_volume_conservative(self):
        rows=self.rows()
        rows[4]['summary_buy']=50
        rows[4]['summary_unknown']=1
        self.assertEqual(evaluate(rows,flow_min=50,persistence_ms=20,horizon_ms=40),[])

    def test_reset_on_level_change(self):
        rows=self.rows()
        rows[1]['summary_buy']=50
        for r in rows[2:]:r['bid_levels_5']=[(99,300)]
        self.assertEqual(evaluate(rows,flow_min=50,persistence_ms=20,horizon_ms=40),[])

    def test_baseline_without_flow(self):
        rows=self.rows()
        out=evaluate(rows,flow_min=0,persistence_ms=20,horizon_ms=40)
        self.assertEqual(out[0]['signal_packet'],3)
