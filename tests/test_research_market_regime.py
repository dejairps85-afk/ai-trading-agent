import unittest
from futures_lab.research_market_regime import market_regime

class RegimeTests(unittest.TestCase):
    def test_regimes(self):
        for prices,expected in [
            (list(range(100,120)),'uptrend'),
            (list(range(120,100,-1)),'downtrend'),
            ([100,101]*10,'range'),
            ([100]*20,'range'),
            ([100,110]*10,'volatile'),
            ([100,101],'insufficient'),
            ([100,101,102,103,102]*4,'range'),
        ]:
            self.assertEqual(market_regime(prices,tick_size=1),expected)
        self.assertEqual(market_regime([100,101,102,103,102],tick_size=1,min_events=5),'mixed')
        with self.assertRaises(ValueError):
            market_regime([100]*20,tick_size=0)
        with self.assertRaises(ValueError):
            market_regime([float('nan')]*20,tick_size=1)
