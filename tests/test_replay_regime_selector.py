import unittest
from datetime import date, timedelta
from decimal import Decimal

from futures_lab.replay_fill_audit import SyntheticFill
from futures_lab.replay_regime_selector import select_synthetic_by_regime


class ReplayRegimeSelectorTests(unittest.TestCase):
    days = tuple(date(2026, 1, 5)+timedelta(days=i) for i in range(6))

    def ledger(self, points):
        return (SyntheticFill("a", 1, 100, "BUY", 1, Decimal(165000)),
                SyntheticFill("b", 2, 200, "SELL", 1, Decimal(165000+points)))

    def run_case(self, a, b, labels=None, **kwargs):
        labels = labels or ["trend"]*6
        regimes = {d: (d-timedelta(days=1), label) for d, label in zip(self.days, labels)}
        strategies = {"a": {d: self.ledger(p) for d,p in zip(self.days,a)},
                      "b": {d: self.ledger(p) for d,p in zip(self.days,b)}}
        return select_synthetic_by_regime("WINZ26", self.days, strategies, regimes,
                                           synthetic=True, lookback=6, min_matches=2, **kwargs)

    def test_prior_only_warmup(self):
        r = self.run_case([50]*6, [25]*6)
        self.assertEqual([d["selected"] for d in r["decisions"]], ["flat","flat","a","a","a","a"])
        self.assertEqual(r["net_brl"], Decimal(20))
        self.assertFalse(r["promotion_approved"])

    def test_future_changes_do_not_change_prior_selection(self):
        a = self.run_case([50]*6,[25]*6)
        b = self.run_case([50,50,-100,-100,-100,-100],[25,25,100,100,100,100])
        self.assertEqual([d["selected"] for d in a["decisions"][:3]],
                         [d["selected"] for d in b["decisions"][:3]])
        self.assertNotEqual(a["decisions"][2]["realized_net_brl"],b["decisions"][2]["realized_net_brl"])

    def test_regime_history_separated(self):
        r = self.run_case([50,50,-50,-50,50,-50],[-50,-50,50,50,-50,50],
                          ["trend","trend","range","range","trend","range"])
        self.assertEqual([d["selected"] for d in r["decisions"]],
                         ["flat","flat","flat","flat","a","b"])

    def test_ties_abstain(self):
        r = self.run_case([50]*6,[50]*6)
        self.assertEqual(r["flat_selections"],6)
        self.assertEqual(r["decisions"][2]["reason"],"tie")

    def test_costs_prevent_nominal_profit_selection(self):
        r = self.run_case([10]*6,[20]*6)
        self.assertEqual(r["flat_selections"],6)
        self.assertEqual(r["decisions"][2]["reason"],"no_qualifying_candidate")

    def test_current_regime_rejected(self):
        d = self.days[0]
        with self.assertRaises(ValueError):
            select_synthetic_by_regime("WINZ26",[d],{"a":{d:()}},{d:(d,"trend")},synthetic=True)

    def test_missing_regime_and_real_rejected(self):
        d = self.days[0]
        for synthetic in (True,False):
            with self.subTest(synthetic=synthetic), self.assertRaises(ValueError):
                select_synthetic_by_regime("WINZ26",[d],{"a":{d:()}},{},synthetic=synthetic)

    def test_unknown_regime_always_abstains(self):
        r = self.run_case([50]*6,[25]*6,["unknown"]*6)
        self.assertEqual(r["flat_selections"],6)
        self.assertTrue(all(d["reason"] == "unknown_regime" for d in r["decisions"]))


if __name__ == "__main__":
    unittest.main()
