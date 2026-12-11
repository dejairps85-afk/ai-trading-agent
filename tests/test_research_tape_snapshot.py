import unittest
from fractions import Fraction as F
from futures_lab.research_tape_snapshot import tape_snapshot

class TapeSnapshotTests(unittest.TestCase):
    def run_case(self,rows):
        return tape_snapshot(rows,symbol="WINZ26",as_of_ns=20,session_start_ns=0,
            absorption_policy=dict(min_volume=10,min_coverage=F(4,5),
                min_delta_ratio=F(1,2),min_run=2,max_range_ticks=1,max_window_ns=5))
    def test_consistency(self):
        r=self.run_case([("WINZ26",1,100,2,"SELL","B"),("WINZ26",17,101,5,"BUY","A"),
                         ("WINZ26",18,101,5,"BUY","A")])
        self.assertEqual(r["profile"]["delta"],r["flow"]["delta"])
        self.assertEqual(r["profile"]["total_volume"],12)
        self.assertEqual(r["absorption"]["volume"],10)
        self.assertFalse(r["live_approved"])
    def test_no_recent(self):
        self.assertIsNone(self.run_case([("WINZ26",1,100,1,"BUY",None)])["absorption"])
    def test_reject(self):
        for rows in ([],[("WDOZ26",1,100,1,"BUY",None)],[("WINZ26",21,100,1,"BUY",None)]):
            with self.assertRaises(ValueError):
                self.run_case(rows)
