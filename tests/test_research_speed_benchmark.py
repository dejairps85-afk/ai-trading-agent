import unittest
from futures_lab.research_speed_benchmark import benchmark_lookup

class SpeedBenchmarkTests(unittest.TestCase):
    def test_small(self):
        r=benchmark_lookup(rows=100,queries=20)
        self.assertTrue(r["parity"])
        self.assertEqual(r["queries"],20)
        for key in ("index_build_seconds","linear_seconds","indexed_seconds"):
            self.assertGreaterEqual(r[key],0)
    def test_budget(self):
        with self.assertRaises(ValueError):
            benchmark_lookup(rows=1000000,queries=1000)
