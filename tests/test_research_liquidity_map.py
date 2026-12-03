import unittest
from futures_lab.research_liquidity_map import LiquidityMap

class LiquidityMapTest(unittest.TestCase):
    def test_persistence(self):
        m=LiquidityMap(4)
        for i in range(4):
            m.observe(i,[(100,10),(99,100)],[(101,10),(102,100 if i==3 else 1)],[(99,5)])
        levels=m.levels(50)
        self.assertEqual(len(levels),1)
        self.assertEqual(levels[0]["price_ticks"],99)
        self.assertEqual(levels[0]["executed_volume"],20)
        self.assertEqual(levels[0]["distance_ticks"],1)
        with self.assertRaises(ValueError):
            m.observe(3,[(100,1)],[(101,1)])
