import unittest
from datetime import date, timedelta
from decimal import Decimal

from futures_lab.replay_regime_detector import SyntheticSession, detect_synthetic_regimes


class ReplayRegimeDetectorTests(unittest.TestCase):
    days = tuple(date(2026,1,5)+timedelta(days=i) for i in range(5))

    def obs(self, offsets, buy=70, sell=30, other=10):
        return SyntheticSession(tuple(Decimal(165000+p) for p in offsets), buy, sell, other)

    def detect(self, prior, **kwargs):
        normal = self.obs((0, 20, 0))
        data = {self.days[0]: normal, self.days[1]: normal, self.days[2]: prior}
        data.update(kwargs.pop("extra", {}))
        return detect_synthetic_regimes("WINZ26", self.days, data, synthetic=True,
                                        baseline_days=2, **kwargs)

    def test_direction_and_range(self):
        for path, label in (((0,10,20),"trend_up"), ((20,10,0),"trend_down"),
                            ((0,20,0),"range"), ((0,0),"range")):
            with self.subTest(label=label):
                r = self.detect(self.obs(path))
                self.assertEqual(r["rows"][3]["regime"],label)

    def test_volatility_priority(self):
        r = self.detect(self.obs((0,15,30)))
        self.assertEqual(r["rows"][3]["regime"],"high_volatility")
        self.assertEqual(r["rows"][3]["relative_range"],Decimal("1.5"))

    def test_flow_and_volume_diagnostics(self):
        row = self.detect(self.obs((0,20),140,60,20))["rows"][3]
        self.assertEqual(row["flow"],"buy")
        self.assertEqual(row["relative_volume"],2)
        self.assertEqual(row["features"]["imbalance"],Decimal("0.4"))
        self.assertEqual(self.detect(self.obs((0,20),0,0,20))["rows"][3]["flow"],"unknown")

    def test_future_observation_cannot_change_current_regime(self):
        a = self.detect(self.obs((0,20)))
        b = self.detect(self.obs((0,20)),extra={self.days[3]:self.obs((0,500))})
        self.assertEqual(a["rows"][:4],b["rows"][:4])

    def test_warmup_missing_and_zero_baseline(self):
        r = self.detect(self.obs((0,20)))
        self.assertEqual([x["regime"] for x in r["rows"][:3]],["unknown"]*3)
        self.assertEqual(r["rows"][4]["regime"],"unknown")
        self.assertNotIn(self.days[0],r["regimes"])
        zero = self.obs((0,0))
        z = self.detect(self.obs((0,20)),extra={self.days[0]:zero,self.days[1]:zero})
        self.assertEqual(z["rows"][3]["reason"],"zero_baseline_range")

    def test_invalid_prices_or_volume(self):
        for obs in (self.obs((0,1)), self.obs((0,20),buy=-1), self.obs((0,20),buy=True)):
            with self.subTest(obs=obs), self.assertRaises(ValueError):
                self.detect(obs)

    def test_real_rejected_and_no_promotion(self):
        with self.assertRaises(ValueError):
            detect_synthetic_regimes("WINZ26",self.days,{},synthetic=False)
        self.assertFalse(self.detect(self.obs((0,20)))["promotion_approved"])

    def test_odd_integer_median_volume_is_exact_decimal(self):
        a = self.obs((0,20,0),70,30,10)
        b = self.obs((0,20,0),71,30,10)
        p = self.obs((0,20),100,100,21)
        row = self.detect(p,extra={self.days[0]:a,self.days[1]:b})["rows"][3]
        self.assertEqual(row["relative_volume"],Decimal(2))
        self.assertIsInstance(row["relative_volume"],Decimal)


if __name__ == "__main__":
    unittest.main()
