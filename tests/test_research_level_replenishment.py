import unittest
from futures_lab.research_level_replenishment import level_replenishment

class LevelTests(unittest.TestCase):
    def run_case(self,rows):
        return level_replenishment(rows,min_cycles=2,min_executed=20)
    def test_replenishment(self):
        r=self.run_case([(1,10,10,10),(2,10,12,10)])
        self.assertTrue(r["possible_replenishment"])
        self.assertEqual(r["additions_lower_bound"],22)
        self.assertFalse(r["iceberg_confirmed"])
        self.assertIsNone(r["direction"])
    def test_reduction(self):
        r=self.run_case([(1,10,2,3)])
        self.assertEqual(r["unexplained_reduction_lower_bound"],5)
        self.assertFalse(r["possible_replenishment"])
    def test_invalid(self):
        for rows in ([],[(1,10,2,3),(2,3,4,1)],[(1,10,2,3),(1,2,4,1)]):
            with self.assertRaises(ValueError):
                self.run_case(rows)
