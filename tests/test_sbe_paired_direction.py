import unittest
from futures_lab.sbe_paired_direction import compare,summarize

class PairedDirectionTests(unittest.TestCase):
    def rows(self):
        return [dict(packet=i,bid_ticks=b,ask_ticks=b+1,interval_start=0,interval_end=4,security_status="OPEN",endpoint_reconciled=True) for i,b in enumerate((100,101,98),1)]
    def test_common_quotes(self):
        r=compare([dict(signal_packet=1,entry_packet=2,exit_packet=3,side=1)],self.rows())[0]
        self.assertEqual(r["original_net_brl"],-5)
        self.assertEqual(r["inverse_net_brl"],1)
        self.assertEqual(r["inverse_stress_net_brl"],-1)
        self.assertEqual(r["signal_to_entry_mid_twice_ticks"],2)
        self.assertEqual(summarize([r])["mid_direction_wrong"],1)
    def test_sell_direction(self):
        r=compare([dict(signal_packet=1,entry_packet=2,exit_packet=3,side=-1)],self.rows())[0]
        self.assertEqual(r["original_net_brl"],1)
        self.assertEqual(r["inverse_net_brl"],-5)
    def test_cross_boundary_rejected(self):
        rows=self.rows();rows[-1]["interval_end"]=5
        with self.assertRaises(ValueError):compare([dict(signal_packet=1,entry_packet=2,exit_packet=3,side=1)],rows)
    def test_flat_price_both_lose(self):
        rows=self.rows();rows[-1].update(bid_ticks=101,ask_ticks=102)
        r=compare([dict(signal_packet=1,entry_packet=2,exit_packet=3,side=1)],rows)[0]
        self.assertEqual(r["original_net_brl"],-2)
        self.assertEqual(r["inverse_net_brl"],-2)
