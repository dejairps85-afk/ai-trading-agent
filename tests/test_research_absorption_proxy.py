import unittest
from fractions import Fraction
from futures_lab.research_absorption_proxy import absorption_features

class AbsorptionProxyTest(unittest.TestCase):
    def test_buy_pressure_without_progress(self):
        def row(px,added):
            return dict(price_ticks=px,quantity=10,inferred_side="buy",
                prior_flow={s:dict(added=added if s=="sell" else 0,increased=0,repriced_in=0) for s in ("buy","sell")})
        self.assertEqual(absorption_features([row(100,0),row(100,20)]),(1,0,1,0))
        self.assertEqual(absorption_features([row(100,0),row(102,20)])[0],Fraction(1,3))
