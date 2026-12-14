import unittest
from types import SimpleNamespace as NS
from datetime import datetime, timezone
from qf_mt5_probe import require_demo, trade_side, stats, dist, sample, contract_codes


class TestProbe(unittest.TestCase):
    def test_gate_blocks_real_and_disconnect(self):
        for mode, connected in [(2, True), (0, False)]:
            api = NS(ACCOUNT_TRADE_MODE_DEMO=0, account_info=lambda: NS(trade_mode=mode),
                     terminal_info=lambda: NS(connected=connected))
            with self.assertRaises(RuntimeError):
                require_demo(api)

    def test_flags_do_not_infer_side(self):
        self.assertEqual([trade_side(i, 32, 64) for i in (0, 32, 64, 96, 8)], [0, 1, -1, 0, 0])

    def test_tick_quality(self):
        rows = [dict(time_msc=t, flags=f, last=10, volume_real=v)
                for t, f, v in [(10, 32, 2.0), (10, 96, 1.5), (9, 64, 0.0)]]
        d = stats(rows, NS(TICK_FLAG_BUY=32, TICK_FLAG_SELL=64))
        self.assertEqual((d["backwards"], d["same_millisecond"], d["unknown_or_conflict"],
                          d["volume_real_integral_positive"]), (1, 1, 1, 1))

    def test_quantiles(self):
        self.assertIsNone(dist([]))
        self.assertEqual(dist([4, 1, 3, 2]), {"p50": 2, "p95": 4, "p99": 4})

    def test_contracts_require_paired_expiries(self):
        self.assertEqual(contract_codes(["DOLF27", "INDZ26", "WINZ26", "WDOF27"]),
                         ("WINZ26", "WDOF27", "INDZ26", "DOLF27"))
        for values in (["WIN$N", "INDZ26", "WDOF27", "DOLF27"],
                       ["WINZ26", "INDG27", "WDOF27", "DOLF27"]):
            with self.assertRaises(ValueError):
                contract_codes(values)

    def test_no_substitute_continuous_or_cfd(self):
        t = datetime.now(timezone.utc)
        api = NS(__version__="test", ACCOUNT_TRADE_MODE_DEMO=0,
                 account_info=lambda: NS(trade_mode=0),
                 terminal_info=lambda: NS(connected=True, build=1, trade_allowed=False),
                 symbols_get=lambda: [NS(name=n) for n in ("WIN$N", "WDOF27.sim", "IND", "USDBRL")])
        r = sample(api, t, t, seconds=0, check=True)
        self.assertEqual(r["orders_sent"], 0)
        self.assertTrue(all(x["status"] == "exact_symbol_not_listed" for x in r["symbols"].values()))
        self.assertFalse(r["native_contract_identity_verified"])


if __name__ == "__main__":
    unittest.main()
