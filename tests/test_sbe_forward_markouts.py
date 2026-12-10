import unittest
from futures_lab.sbe_forward_markouts import evaluate_markouts, summarize


class MarkoutTests(unittest.TestCase):
    def rows(self):
        return [dict(packet=p,security_status="OPEN",endpoint_reconciled=True,
                     interval_start=0,interval_end=10,bid_ticks=100+p,ask_ticks=102+p)
                for p in range(1,11)]

    def test_buy_and_sell_direction(self):
        signals=[dict(end_packet=3,hypothesis="possible_buy_absorption"),
                 dict(end_packet=6,hypothesis="possible_sell_absorption")]
        results=evaluate_markouts(signals,self.rows(),horizons=(2,))
        self.assertEqual([r["signed_mid_move_ticks"] for r in results],["2","-2"])
        self.assertEqual(results[0]["evaluation_end"],5)
        self.assertFalse(results[0]["executable_pnl"])
        self.assertEqual(len(summarize(results)),2)

    def test_gap_phase_and_interval_boundary_block(self):
        signal=[dict(end_packet=3,hypothesis="possible_buy_absorption")]
        for changed in ([r for r in self.rows() if r["packet"]!=4],
                        [dict(r,security_status="PAUSE") if r["packet"]==4 else r for r in self.rows()],
                        [dict(r,interval_start=4) if r["packet"]==4 else r for r in self.rows()]):
            self.assertEqual(evaluate_markouts(signal,changed,horizons=(2,)),[])

    def test_control_no_signed_return(self):
        result=evaluate_markouts([dict(end_packet=3,hypothesis="none")],self.rows(),horizons=(2,))
        self.assertIsNone(result[0]["signed_mid_move_ticks"])

    def test_insufficient_evidence_not_control(self):
        self.assertEqual(evaluate_markouts([dict(end_packet=3,hypothesis="insufficient_evidence")],self.rows(),horizons=(2,)),[])
