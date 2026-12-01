import unittest
from futures_lab.research_order_book import ResearchBook
from futures_lab.research_aggression_flow import AggressionFlow
from futures_lab.research_integrated_decision import evaluate_window

class IntegratedTests(unittest.TestCase):
    def test_pipeline(self):
        b=ResearchBook()
        b.reset(1,[('a','bid',118,90),('b','ask',119,10)])
        f=AggressionFlow(3)
        args=dict(tick_size=1,synchronized=True,transient=False)
        prices=list(range(100,120))
        self.assertEqual(evaluate_window(b,f,prices,**args)['reason'],'flow_warmup')
        for i in range(3):
            f.append(i,'buy',10)
        result=evaluate_window(b,f,prices,**args)
        self.assertEqual(result['decision'],'buy_candidate')
        self.assertFalse(result['live_approved'])
        self.assertFalse(result['training_approved'])
        self.assertEqual(evaluate_window(b,f,prices,**(args|dict(synchronized=False)))['decision'],'flat')
        self.assertEqual(evaluate_window(b,f,prices,**(args|dict(transient=None)))['decision'],'flat')
        b.apply(2,'cancel','b')
        self.assertEqual(evaluate_window(b,f,prices,**args)['reason'],'missing_or_crossed_quotes')
