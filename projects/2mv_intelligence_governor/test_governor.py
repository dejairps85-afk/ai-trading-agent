import unittest

from governor import (
    Action,
    CentroidRegimeClassifier,
    FeatureVector,
    Regime,
    SimulatorPolicy,
)


def fv(volume, spread, efficiency, pnl=0, peak=0, age=10, minute=600):
    return FeatureVector(
        volume_z=volume,
        aggression_abs_z=1.0,
        spread_ticks=spread,
        atr_points=100.0,
        realized_vol=1.0,
        efficiency_ratio=efficiency,
        speed_points_min=20.0,
        minute_of_day=minute,
        pnl_reais=pnl,
        peak_pnl_reais=peak,
        consecutive_losses=0,
        data_age_ms=age,
    )


class GovernorTests(unittest.TestCase):
    def trained(self):
        model = CentroidRegimeClassifier()
        model.fit([
            (fv(2.0, 1.0, 0.8), Regime.LIQUID_DIRECTIONAL),
            (fv(1.8, 1.0, 0.7), Regime.LIQUID_DIRECTIONAL),
            (fv(-1.0, 1.0, 0.1), Regime.SLOW_SIDEWAYS),
            (fv(-0.8, 1.0, 0.2), Regime.SLOW_SIDEWAYS),
        ])
        return model

    def test_real_account_is_always_forbidden(self):
        features = fv(2.0, 1.0, 0.8)
        prediction = self.trained().predict(features)
        decision = SimulatorPolicy(min_confidence=0).decide(
            features, prediction, account_mode="REAL"
        )
        self.assertEqual(Action.HOLD, decision.action)
        self.assertEqual("real_account_forbidden", decision.reason)

    def test_stale_data_blocks_entries(self):
        features = fv(2.0, 1.0, 0.8, age=5000)
        prediction = self.trained().predict(features)
        decision = SimulatorPolicy(min_confidence=0).decide(
            features, prediction, account_mode="SIMULATOR"
        )
        self.assertEqual(Action.BLOCK_NEW_ENTRIES, decision.action)
        self.assertEqual("stale_data", decision.reason)

    def test_directional_regime_can_be_allowed_in_simulator(self):
        features = fv(2.0, 1.0, 0.8)
        prediction = self.trained().predict(features)
        decision = SimulatorPolicy(min_confidence=0).decide(
            features, prediction, account_mode="SIMULATOR"
        )
        self.assertEqual(Regime.LIQUID_DIRECTIONAL, prediction.regime)
        self.assertEqual(Action.ALLOW, decision.action)


if __name__ == "__main__":
    unittest.main()
