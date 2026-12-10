import unittest
from futures_lab.session_pattern_evidence import summarize_pattern
class SessionPatternEvidenceTests(unittest.TestCase):
    def session(self,i,n,value):
        return dict(date=f"2026-11-{i:02}",sha256=f"{i:064x}",independent_session_verified=True,frozen_settings_verified=True,observations=[dict(start_packet=4*j,signal_packet=4*j+1,entry_packet=4*j+2,exit_packet=4*j+3,pattern="stalled_flow",flow=1,depth="ask",buy_stress_net_brl=value,sell_stress_net_brl=-value) for j in range(n)])
    def run_case(self,sessions,**kw):
        return summarize_pattern(sessions,pattern=["stalled_flow",1,"ask"],discovery_dates=kw.get("discovery_dates",()),hypotheses=280)
    def test_large_day_does_not_dominate(self):
        r=self.run_case([self.session(1,1000,3),self.session(2,1,-3)])
        self.assertEqual(r["buy_stress_mean_brl"],0)
        self.assertGreater(r["buy_stress_pooled_mean_brl"],2)
        self.assertEqual(r["buy_stress_win_lower_session_aware"],0)
    def test_empty_session_not_counted_as_occurrence(self):
        r=self.run_case([self.session(1,2,3),self.session(2,0,3)])
        self.assertEqual(r["independent_sessions"],1)
        self.assertEqual(r["sessions_without_occurrences"],1)
    def test_reused_day_rejected(self):
        with self.assertRaises(ValueError):self.run_case([self.session(1,1,3)],discovery_dates=["2026-11-01"])
    def test_unverified_rejected(self):
        s=self.session(1,1,3);s["independent_session_verified"]=False
        with self.assertRaises(ValueError):self.run_case([s])
    def test_overlap_rejected(self):
        s=self.session(1,2,3);s["observations"][1]["start_packet"]=3
        with self.assertRaises(ValueError):self.run_case([s])
