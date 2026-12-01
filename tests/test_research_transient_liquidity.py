import unittest
from futures_lab.research_transient_liquidity import transient_liquidity

class TransientTests(unittest.TestCase):
    def test_filter(self):
        base=dict(book_valid=True,added=1000,cancelled=950,executed=50,lifetime_ms=200)
        self.assertTrue(transient_liquidity(**base))
        self.assertIsNone(transient_liquidity(**(base|dict(book_valid=False))))
        self.assertFalse(transient_liquidity(**(base|dict(lifetime_ms=501))))
        self.assertFalse(transient_liquidity(**(base|dict(cancelled=800,executed=200))))
        self.assertFalse(transient_liquidity(**(base|dict(added=50,cancelled=50,executed=0))))
        with self.assertRaises(ValueError):
            transient_liquidity(**(base|dict(executed=100)))
