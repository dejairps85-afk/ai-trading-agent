import unittest
from datetime import date, timedelta
from decimal import Decimal
from futures_lab.replay_fill_audit import SyntheticFill
from futures_lab.replay_regime_detector import SyntheticSession
from futures_lab.replay_regime_experiment import run_synthetic_regime_experiment


class ReplayRegimeExperimentTests(unittest.TestCase):
    days = tuple(date(2026, 1, 5)+timedelta(days=i) for i in range(8))

    def ledger(self, pts):
        return (SyntheticFill("a",1,100,"BUY",1,Decimal(165000)),
                SyntheticFill("b",2,200,"SELL",1,Decimal(165000+pts)))

    def setup_case(self):
        obs = {d: SyntheticSession((Decimal(165000),Decimal(165020)),70,30,10)
               for d in self.days}
        strategies = {"a": {d:self.ledger(50) for d in self.days[1:]},
                      "b": {d:self.ledger(25) for d in self.days[1:]}}
        return obs, strategies

    def run_case(self, obs, strategies, **kw):
        return run_synthetic_regime_experiment("WINZ26",self.days,obs,strategies,
               synthetic=True,baseline_days=2,lookback=6,min_matches=2,**kw)

    def test_end_to_end_accounting(self):
        r = self.run_case(*self.setup_case())
        self.assertEqual([x["selected"] for x in r["selection"]["decisions"]],
                         ["flat","flat","flat","flat","a","a","a"])
        self.assertEqual(r["selection"]["net_brl"],15)
        self.assertEqual([s["net_brl"] for s in r["comparison"]["strategies"]["adaptive"]["scenarios"]],
                         [27,21,15,9])
        self.assertEqual(r["comparison"]["strategies"]["flat"]["round_trip_count"],0)
        self.assertFalse(r["promotion_approved"])

    def test_future_changes_do_not_alter_prefix(self):
        obs, arms = self.setup_case()
        r = self.run_case(obs,arms)
        arms["a"][self.days[5]] = self.ledger(-100)
        obs[self.days[5]] = SyntheticSession((Decimal(165000),Decimal(165500)),70,30,10)
        s = self.run_case(obs,arms)
        self.assertEqual([d["selected"] for d in r["selection"]["decisions"][:5]],
                         [d["selected"] for d in s["selection"]["decisions"][:5]])
        self.assertNotEqual(r["selection"]["decisions"][4]["realized_net_brl"],
                            s["selection"]["decisions"][4]["realized_net_brl"])

    def test_missing_data_forces_flat(self):
        obs, arms = self.setup_case()
        del obs[self.days[4]]
        r = self.run_case(obs,arms)
        self.assertEqual(r["selection"]["decisions"][4]["selected"],"flat")
        self.assertEqual(r["selection"]["decisions"][4]["reason"],"unknown_regime")

    def test_generator_ledgers_materialized_once(self):
        obs, arms = self.setup_case()
        arms = {n:{d:iter(v) for d,v in a.items()} for n,a in arms.items()}
        self.assertEqual(self.run_case(obs,arms)["selection"]["net_brl"],15)

    def test_extra_primary_stress_preserves_decisions(self):
        r = self.run_case(*self.setup_case(),primary_ticks=4)
        self.assertEqual(r["selection"]["net_brl"],3)
        self.assertEqual([s["ticks_per_leg"] for s in
                          r["comparison"]["strategies"]["adaptive"]["scenarios"]],[0,1,2,3,4])

    def test_missing_ledger_and_reserved_name_rejected(self):
        obs, arms = self.setup_case()
        del arms["a"][self.days[1]]
        with self.assertRaises(ValueError):
            self.run_case(obs,arms)
        obs, arms = self.setup_case()
        arms["adaptive"] = arms["a"]
        with self.assertRaises(ValueError):
            self.run_case(obs,arms)

    def test_real_data_rejected(self):
        with self.assertRaises(ValueError):
            run_synthetic_regime_experiment("WINZ26",self.days,{}, {},synthetic=False)


if __name__ == "__main__":
    unittest.main()
