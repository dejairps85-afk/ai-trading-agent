import unittest
from futures_lab.research_replenishment import replenishment_candidate

class ReplenishmentTests(unittest.TestCase):
    def test_repeated_level(self):
        cycles=[('bid',100,40,30)]*3
        self.assertTrue(replenishment_candidate(cycles,book_valid=True))
        self.assertFalse(replenishment_candidate(cycles,book_valid=False))
        self.assertFalse(replenishment_candidate(cycles[:2],book_valid=True))
        self.assertFalse(replenishment_candidate(cycles[:2]+[('bid',105,40,30)],book_valid=True))
        self.assertFalse(replenishment_candidate(cycles[:2]+[('bid',100,40,19)],book_valid=True))
        self.assertTrue(replenishment_candidate([('ask',100,40,20)]*3,book_valid=True))
        self.assertFalse(replenishment_candidate([('bid',100,10,10)]*3,book_valid=True))
