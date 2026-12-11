import unittest
from futures_lab.sbe_quote_benchmark import quote_benchmark


class QuoteBenchmarkTests(unittest.TestCase):
    def rows(self):
        return [dict(packet=p,security_status="OPEN",endpoint_reconciled=True,
                     interval_start=0,interval_end=12,bid_ticks=100+p,ask_ticks=102+p)
                for p in range(1,13)]

    def test_latency_spread_cost_and_slippage(self):
        r=quote_benchmark([dict(end_packet=2,hypothesis="possible_buy_absorption")],self.rows(),
                          horizons=(4,),slippage_ticks_per_side=1)[0]
        self.assertEqual((r["entry_packet"],r["exit_packet"]),(3,7))
        self.assertEqual(r["gross_quote_ticks"],2)
        self.assertEqual(r["net_quote_brl"],"-1.00")
        self.assertFalse(r["fills_verified"])

    def test_controls_both_directions(self):
        out=quote_benchmark([dict(end_packet=2,hypothesis="none")],self.rows(),horizons=(4,))
        self.assertEqual([r["net_quote_brl"] for r in out],["1.00","-7.00"])

    def test_gap_and_phase(self):
        signal=[dict(end_packet=2,hypothesis="possible_sell_absorption")]
        for rows in ([r for r in self.rows() if r["packet"]!=4],
                     [dict(r,security_status="PAUSE") if r["packet"]==4 else r for r in self.rows()]):
            self.assertEqual(quote_benchmark(signal,rows,horizons=(4,)),[])

    def test_no_zero_latency(self):
        with self.assertRaises(ValueError):
            quote_benchmark([],self.rows(),latency_packets=0)
