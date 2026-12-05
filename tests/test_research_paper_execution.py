import unittest
from futures_lab.research_paper_execution import PaperPosition

class PaperTests(unittest.TestCase):
    def make(self,**kw):
        base=dict(side='buy',bid=100,ask=101,quantity=2,stop_ticks=5,gain_ticks=20,breakeven_trigger=5,trailing_trigger=10,trailing_offset=4,tick_value_cents=100,cost_cents=200)
        return PaperPosition(**(base|kw))

    def test_gain(self):
        p=self.make()
        self.assertEqual(p.observe(123,124)['net_cents'],3600)
        with self.assertRaises(ValueError):
            p.observe(123,124)

    def test_gap(self):
        self.assertEqual(self.make().observe(90,91)['net_cents'],-3000)

    def test_trailing(self):
        p=self.make()
        self.assertIsNone(p.observe(113,114))
        self.assertEqual(p.stop,6)
        self.assertEqual(p.observe(109,110)['net_cents'],800)

    def test_short(self):
        p=self.make(side='sell')
        self.assertEqual(p.observe(77,78)['net_cents'],3600)
