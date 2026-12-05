import unittest
from futures_lab.umdf_flow import Flow
from futures_lab.research_entry_filter import filter_entry


class EntryFilterTests(unittest.TestCase):
    def run_filter(self, side=1, previous=Flow(100,0,0),
                   current=Flow(100,0,0), move=3, **changes):
        p=dict(symbol="WINV26",start_ns=100,end_ns=110,
               start_ticks=100,end_ticks=106)
        c=dict(symbol="WINV26",start_ns=110,end_ns=120,
               start_ticks=106,end_ticks=106+move)
        args=dict(route=dict(mode="PAPER_ONLY",symbol="WINV26",
                  direction=side,observed_ns=120,as_of_ns=121),
                  previous=previous,current=current,symbol="WINV26",
                  previous_window=p,current_window=c,min_delta=20,
                  max_displacement=1)
        args.update(changes)
        return filter_entry(**args)

    def test_preserves_unopposed_signal(self):
        r=self.run_filter()
        self.assertEqual(r["direction"],1)
        self.assertFalse(r["live_approved"])

    def test_absorption_veto_both_sides(self):
        for side,flow in ((1,Flow(100,0,0)),(-1,Flow(0,100,0))):
            r=self.run_filter(side=side,current=flow,move=0)
            self.assertIsNone(r["direction"])
            self.assertIn("opposing_absorption",r["reasons"])

    def test_exhaustion_veto(self):
        r=self.run_filter(current=Flow(30,0,0),move=2)
        self.assertIsNone(r["direction"])
        self.assertIn("directional_exhaustion",r["reasons"])

    def test_unknown_flow_and_abstention(self):
        self.assertIn("insufficient_flow_evidence",
            self.run_filter(current=Flow(0,0,100))["reasons"])
        self.assertIsNone(self.run_filter(side=None)["direction"])

    def test_misaligned_evidence(self):
        with self.assertRaises(ValueError):
            self.run_filter(route=dict(mode="PAPER_ONLY",symbol="WINV26",
                direction=1,observed_ns=120,as_of_ns=119))
        with self.assertRaises(ValueError):
            self.run_filter(symbol="WDOV26")
