import unittest
from futures_lab.sbe_absorption_time import evaluate

class AbsorptionTimeTests(unittest.TestCase):
    def rows(self):
        return [dict(packet=p,sending_ns=p*10000000,interval_start=0,interval_end=20,endpoint_reconciled=True,security_status="OPEN",bid_ticks=100,ask_ticks=101,bid_levels_5=[(100,300)],ask_levels_5=[(101,10)],summary_buy=0,summary_sell=50 if p==3 else 0,summary_unknown=0) for p in range(1,21)]
    def run_case(self,rows):
        return evaluate(rows,persistence_ms=20,horizon_ms=40,flow_min=50)
    def test_bid_resists_sell_aggression(self):
        r=self.run_case(self.rows())[0]
        self.assertEqual((r["signal_packet"],r["side"]),(3,1))
        self.assertFalse(r["replenishment_verified"])
    def test_following_buy_flow_not_absorption(self):
        rows=self.rows();rows[2].update(summary_sell=0,summary_buy=50)
        self.assertEqual(self.run_case(rows),[])
    def test_level_break_invalidates_observation(self):
        rows=self.rows()
        rows[1]['summary_sell']=50
        rows[2]['summary_sell']=0
        for r in rows[2:]:r.update(bid_ticks=98,ask_ticks=99,bid_levels_5=[(98,300)],ask_levels_5=[(99,10)])
        self.assertEqual(self.run_case(rows),[])
    def test_unknown_volume_blocks(self):
        rows=self.rows();rows[2]["summary_unknown"]=1
        self.assertEqual(self.run_case(rows),[])
    def test_ask_resists_buy_aggression(self):
        rows=self.rows()
        for r in rows:r.update(bid_levels_5=[(100,10)],ask_levels_5=[(101,300)],summary_buy=r["summary_sell"],summary_sell=0)
        self.assertEqual(self.run_case(rows)[0]["side"],-1)
