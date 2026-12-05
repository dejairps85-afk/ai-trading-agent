import unittest
from futures_lab.research_adaptive_score import adaptive_score

class AdaptiveScoreTests(unittest.TestCase):
    def test_decisions(self):
        base=dict(book_valid=True,flow_valid=True,coverage=1,delta='0.5',imbalance='0.4',regime='uptrend',transient=False)
        self.assertEqual(adaptive_score(**base)['decision'],'buy_candidate')
        self.assertEqual(adaptive_score(**(base|dict(delta='-0.5',imbalance='-0.4',regime='downtrend')))['decision'],'sell_candidate')
        for change in (dict(book_valid=False),dict(flow_valid=False),dict(transient=True),dict(transient=None),dict(coverage='0.8'),dict(regime='volatile'),dict(regime='range'),dict(regime='downtrend'),dict(bid_absorption=True,ask_absorption=True)):
            self.assertEqual(adaptive_score(**(base|change))['decision'],'flat')
        self.assertEqual(adaptive_score(**(base|dict(regime='range',bid_absorption=True)))['decision'],'buy_candidate')
