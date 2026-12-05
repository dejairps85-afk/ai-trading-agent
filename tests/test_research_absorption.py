import unittest
from futures_lab.research_absorption import absorption_candidate

class AbsorptionTests(unittest.TestCase):
    def test_gates(self):
        base=dict(book_valid=True,side='bid',executed=200,replenished=120,start_price=100,end_price=95,tick_size=5)
        self.assertTrue(absorption_candidate(**base))
        for change in (dict(book_valid=False),dict(executed=99),dict(replenished=99),dict(end_price=90)):
            self.assertFalse(absorption_candidate(**(base|change)))
        self.assertTrue(absorption_candidate(**(base|dict(side='ask',end_price=105))))
        self.assertFalse(absorption_candidate(**(base|dict(side='ask',end_price=110))))
        with self.assertRaises(ValueError):
            absorption_candidate(**(base|dict(tick_size=0)))
