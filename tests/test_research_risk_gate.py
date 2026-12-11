import unittest
from futures_lab.research_risk_gate import risk_gate

class RiskTests(unittest.TestCase):
    def test_sizing(self):
        base=dict(decision='buy_candidate',equity=10000,session_pnl=0,stop_ticks=10,tick_value=1,round_trip_cost=2,risk_fraction='0.01',daily_loss_limit=150,max_contracts=5,data_valid=True)
        self.assertEqual(risk_gate(**base)['contracts'],5)
        self.assertEqual(risk_gate(**(base|dict(session_pnl=-125)))['contracts'],2)
        for change in (dict(session_pnl=-150),dict(open_contracts=1),dict(data_valid=False),dict(decision='flat'),dict(equity=100)):
            self.assertEqual(risk_gate(**(base|change))['contracts'],0)
        self.assertFalse(risk_gate(**base)['live_approved'])
        with self.assertRaises(ValueError):
            risk_gate(**(base|dict(risk_fraction='0.02')))
