import unittest
from futures_lab.sbe_scalp_flow_exit import evaluate

class ScalpFlowExitTests(unittest.TestCase):
    def rows(self):
        rows=[]
        for p in range(1,25):
            b=100 if p<10 else 94
            rows.append(dict(packet=p,sending_ns=p*10000000,interval_start=0,interval_end=24,endpoint_reconciled=True,security_status="OPEN",bid_ticks=b,ask_ticks=b+1,bid_levels_5=[(b,300)],ask_levels_5=[(b+1,10)],summary_buy=50 if p==3 else 0,summary_sell=50 if p in (6,8) else 0,summary_unknown=0))
        return rows
    def evaluate(self,rows,**kw):
        return evaluate(rows,persistence_ms=20,horizon_ms=100,target_brl=4,stop_brl=10,flow_min=50,flow_exit_min=50,stall_ms=20,**kw)
    def test_stall_with_adverse_flow(self):
        r=self.evaluate(self.rows())[0]
        self.assertEqual((r["entry_packet"],r["trigger_packet"],r["exit_packet"]),(4,6,7))
        self.assertEqual(r["exit_reason"],"flow_invalidation")
        self.assertEqual(r["net_quote_brl"],-2)
    def test_reversal_requires_fresh_flow_and_new_entry(self):
        a,b=self.evaluate(self.rows(),reverse_on_flow=True)[:2]
        self.assertTrue(b["reversal_leg"])
        self.assertEqual((b["signal_packet"],b["entry_packet"]),(8,9))
        self.assertGreater(b["signal_packet"],a["exit_packet"])
        self.assertEqual(b["side"],-1)
        self.assertEqual(b["net_quote_brl"],4)
    def test_no_reversal_without_new_flow(self):
        rows=self.rows()
        rows[7]["summary_sell"]=0
        rs=self.evaluate(rows,reverse_on_flow=True)
        self.assertFalse(any(r["reversal_leg"] for r in rs))
    def test_unknown_flow_conservative(self):
        rows=self.rows()
        rows[5]["summary_unknown"]=50
        r=self.evaluate(rows)[0]
        self.assertNotEqual(r["trigger_packet"],6)
    def test_protective_stop_not_reversed(self):
        rows=self.rows()
        for r in rows[4:]:
            r["bid_ticks"]=80;r["ask_ticks"]=81
            r["bid_levels_5"]=[(80,300)];r["ask_levels_5"]=[(81,10)]
        rs=self.evaluate(rows,reverse_on_flow=True)
        self.assertEqual(rs[0]["exit_reason"],"emergency_stop")
        self.assertFalse(any(r["reversal_leg"] for r in rs))
