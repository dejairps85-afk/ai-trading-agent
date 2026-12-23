import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from dataset import MarketRow, build_samples
from governor import Action, CentroidRegimeClassifier, FeatureVector, Regime, SimulatorPolicy
from runtime import AuditLog, GovernorRuntime, RuntimeConfig
from evaluation import compare, performance, Trade


def feature(volume=2.0, efficiency=0.8, age=10):
    return FeatureVector(volume, 1.0, 1.0, 100.0, 1.0, efficiency,
                         20.0, 600.0, 0.0, 0.0, 0.0, age)


class ProjectTests(unittest.TestCase):
    def model(self):
        model = CentroidRegimeClassifier()
        model.fit([(feature(2, .8), Regime.LIQUID_DIRECTIONAL),
                   (feature(1.8, .7), Regime.LIQUID_DIRECTIONAL),
                   (feature(-1, .1), Regime.SLOW_SIDEWAYS),
                   (feature(-.8, .2), Regime.SLOW_SIDEWAYS)])
        return model

    def test_no_real_account_runtime(self):
        with self.assertRaisesRegex(ValueError, "real account"):
            RuntimeConfig(mode="SIMULATOR", account_mode="REAL").validate()

    def test_shadow_never_interferes(self):
        with tempfile.TemporaryDirectory() as tmp:
            runtime = GovernorRuntime(self.model(), SimulatorPolicy(min_confidence=0),
                                      RuntimeConfig(), AuditLog(Path(tmp) / "audit.jsonl"))
            result = runtime.evaluate(feature())
            self.assertEqual("hold", result["effective_action"])
            self.assertEqual("allow", result["recommended_action"])

    def test_stale_data_blocks(self):
        prediction = self.model().predict(feature(age=5000))
        decision = SimulatorPolicy(min_confidence=0).decide(
            feature(age=5000), prediction, account_mode="SIMULATOR")
        self.assertEqual(Action.BLOCK_NEW_ENTRIES, decision.action)

    def test_features_are_historical_only(self):
        start = datetime(2026, 9, 1, 9, tzinfo=timezone.utc)
        rows = [MarketRow(start + timedelta(minutes=i), 100+i, 101+i, 99+i,
                          1000+i, 10, 1, 0, 0, 0, 0, "s1") for i in range(30)]
        samples = build_samples(rows, window=5, forward_horizon=2)
        self.assertEqual(rows[5].timestamp, samples[0].timestamp)
        self.assertEqual(rows[7].close, samples[0].forward_close)

    def test_model_roundtrip(self):
        model = self.model()
        restored = CentroidRegimeClassifier.from_state(model.state())
        self.assertEqual(model.predict(feature()).regime,
                         restored.predict(feature()).regime)

    def test_performance_drawdown(self):
        result = performance([100, -40, -90, 50])
        self.assertEqual(130, result.max_drawdown)
        self.assertEqual(20, result.net_pnl)

    def test_counterfactual_never_invents_trade(self):
        start = datetime(2026, 9, 1, 9, tzinfo=timezone.utc)
        samples = []
        from dataset import Sample
        for i in range(2):
            samples.append(Sample(start + timedelta(minutes=i), "s1",
                                  feature(2, .8), 100, 110))
        trades = [Trade("s1", start + timedelta(seconds=30),
                        start + timedelta(minutes=1), 25.0)]
        result = compare(samples, trades, self.model(),
                         SimulatorPolicy(min_confidence=0))
        self.assertEqual(1, result.baseline.trades)
        self.assertLessEqual(result.governed.trades, result.baseline.trades)


if __name__ == "__main__":
    unittest.main()
