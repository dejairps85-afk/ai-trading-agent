import unittest
from futures_lab.sbe_ofi_comparison import compare

class OFIComparisonTests(unittest.TestCase):
    def rows(self):
        return [dict(packet=p,interval_start=0,interval_end=12,security_status="OPEN",endpoint_reconciled=True,bid_ticks=100+p,ask_ticks=102+p,imbalance_numerator=3,imbalance_denominator=5,ofi_proxy=[1,0,0,0,0]) for p in range(1,13)]

    def test_causal_disjoint_episodes(self):
        out=compare(self.rows(),window=2,horizon=2)
        self.assertEqual(len(out),8)
        trades=[r for r in out if r["model"]=="agreement"]
        self.assertEqual([(r["signal_end"],r["entry"],r["exit"]) for r in trades],[(2,3,5),(7,8,10)])
        self.assertEqual(trades[0]["net_quote_brl"],-1)
        self.assertFalse(trades[0]["training_approved"])

    def test_gap_excludes_episode(self):
        out=compare([r for r in self.rows() if r["packet"]!=3],window=2,horizon=2)
        self.assertEqual(len(out),4)

    def test_future_imbalance_does_not_change_signal(self):
        rows=self.rows()
        rows[2]["imbalance_numerator"]=-5
        rows[2]["ofi_proxy"]=[-1000]*5
        self.assertEqual(compare(rows,window=2,horizon=2)[0]["side"],1)

    def test_duplicate_rejected(self):
        rows=self.rows()
        with self.assertRaises(ValueError):compare(rows+rows[:1],window=2,horizon=2)
