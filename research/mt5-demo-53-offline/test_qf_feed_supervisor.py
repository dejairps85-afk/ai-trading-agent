import unittest
from qf_feed_supervisor import (FeedSupervisor, GlobalHealth, ModelSpec,
                                SymbolHealth, SymbolStatus)

MODELS = [ModelSpec("mini", ("WIN",)), ModelSpec("pareado", ("WIN", "DOL"))]


def ok(sym, t):
    return SymbolHealth(sym, t, True, True)


def stale(sym, t, reason="stale_feed"):
    return SymbolHealth(sym, t, False, False, reason)


class TestFeedSupervisor(unittest.TestCase):
    def setUp(self):
        self.sup = FeedSupervisor(MODELS, warmup_checks=3)

    def decide(self, t, health, glob=GlobalHealth()):
        return {d.model: d for d in self.sup.evaluate(t, health, glob)}

    def test_stale_dol_suspends_only_dependent_mini_continues(self):
        d = self.decide(1000, {"WIN": ok("WIN", 1000),
                               "DOL": stale("DOL", 1000, "dol_12380ms")})
        self.assertTrue(d["mini"].allowed)
        self.assertFalse(d["pareado"].allowed)
        self.assertEqual(d["pareado"].suspended_by, ("DOL",))
        self.assertIn("dol_12380ms", d["pareado"].reason)

    def test_stale_wdo_dependency_suspends_dependent(self):
        sup = FeedSupervisor([ModelSpec("wdo_model", ("WDO",)),
                              ModelSpec("mini", ("WIN",))])
        d = {x.model: x for x in sup.evaluate(
            0, {"WDO": stale("WDO", 0), "WIN": ok("WIN", 0)})}
        self.assertFalse(d["wdo_model"].allowed)
        self.assertTrue(d["mini"].allowed)

    def test_global_failures_fail_closed_for_all(self):
        for glob in (GlobalHealth(account_ok=False),
                     GlobalHealth(clock_ok=False),
                     GlobalHealth(connection_ok=False)):
            d = self.decide(0, {"WIN": ok("WIN", 0), "DOL": ok("DOL", 0)},
                            glob)
            self.assertFalse(d["mini"].allowed)
            self.assertFalse(d["pareado"].allowed)
            self.assertTrue(d["mini"].reason.startswith("global_"))

    def test_recovery_requires_coverage_and_full_warmup(self):
        self.decide(0, {"WIN": ok("WIN", 0), "DOL": stale("DOL", 0)})
        # Fresh but coverage not proven: still suspended, no warmup credit.
        d = self.decide(1, {"WIN": ok("WIN", 1),
                            "DOL": SymbolHealth("DOL", 1, True, False)})
        self.assertFalse(d["pareado"].allowed)
        self.assertEqual(self.sup.symbol_status("DOL"), SymbolStatus.STALE)
        for t in (2, 3):
            d = self.decide(t, {"WIN": ok("WIN", t), "DOL": ok("DOL", t)})
            self.assertFalse(d["pareado"].allowed)  # warmup incomplete
            self.assertTrue(d["mini"].allowed)
        d = self.decide(4, {"WIN": ok("WIN", 4), "DOL": ok("DOL", 4)})
        self.assertTrue(d["pareado"].allowed)
        self.assertEqual(self.sup.symbol_status("DOL"), SymbolStatus.ACTIVE)

    def test_stale_during_warmup_resets_recovery(self):
        self.decide(0, {"WIN": ok("WIN", 0), "DOL": stale("DOL", 0)})
        self.decide(1, {"WIN": ok("WIN", 1), "DOL": ok("DOL", 1)})
        self.decide(2, {"WIN": ok("WIN", 2), "DOL": ok("DOL", 2)})
        self.decide(3, {"WIN": ok("WIN", 3), "DOL": stale("DOL", 3)})
        d = self.decide(4, {"WIN": ok("WIN", 4), "DOL": ok("DOL", 4)})
        self.assertFalse(d["pareado"].allowed)

    def test_future_health_evidence_refused_causality(self):
        d = self.decide(1000, {"WIN": ok("WIN", 1000),
                               "DOL": ok("DOL", 2000)})  # from the future
        self.assertFalse(d["pareado"].allowed)
        self.assertIn("future_health_evidence", d["pareado"].reason)
        self.assertTrue(d["mini"].allowed)

    def test_missing_health_evidence_suspends_dependent_only(self):
        d = self.decide(0, {"WIN": ok("WIN", 0)})
        self.assertTrue(d["mini"].allowed)
        self.assertFalse(d["pareado"].allowed)

    def test_30min_continuous_simulated(self):
        # 1 check/second for 30 min; DOL stale minutes 10-13 (like the
        # 3m50 interruption), then coverage+warmup recovery.
        sup = FeedSupervisor(MODELS, warmup_checks=3)
        for sec in range(1800):
            t = sec * 1000
            dol = stale("DOL", t, "dol_stale") if 600 <= sec < 830 \
                else ok("DOL", t)
            sup.evaluate(t, {"WIN": ok("WIN", t), "DOL": dol})
        mini, par = sup.metrics["mini"], sup.metrics["pareado"]
        self.assertEqual(mini["allowed"], 1800)      # never blocked by DOL
        self.assertEqual(mini["suspended"], 0)
        # pareado suspended 230 stale checks + 2 warmup checks.
        self.assertEqual(par["suspended"], 232)
        self.assertEqual(par["allowed"], 1800 - 232)
        self.assertEqual(sup.symbol_status("DOL"), SymbolStatus.ACTIVE)


if __name__ == "__main__":
    unittest.main()
