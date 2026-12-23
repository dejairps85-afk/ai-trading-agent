import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from dataset import DatasetValidationError, MarketRow, build_samples, inspect_csv, load_csv
from governor import Action, CentroidRegimeClassifier, FeatureVector, Regime, SimulatorPolicy
from runtime import AuditLog, GovernorRuntime, RuntimeConfig
from evaluation import compare, performance, Trade
from cutoff import EquityPoint, evaluate_cutoff, learn_cutoff
from reduced import ReducedFeatures, ReducedShadowClassifier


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
                          1000+i, 10, 1, 0, 0, 0, 0, "s1", "complete")
                for i in range(30)]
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

    def test_windows_and_labels_never_cross_session(self):
        start = datetime(2026, 9, 1, 9, tzinfo=timezone.utc)
        rows = []
        for session in ("s1", "s2"):
            rows.extend(MarketRow(start + timedelta(days=len(rows) // 8, minutes=i),
                                  100+i, 101+i, 99+i, 1000, 10, 1, 0, 0, 0, 0,
                                  session, "complete") for i in range(8))
        samples = build_samples(rows, window=5, forward_horizon=2)
        self.assertEqual(6, len(samples))
        self.assertTrue(all(sample.session in {"s1", "s2"} for sample in samples))

    def test_censored_session_is_excluded(self):
        start = datetime(2026, 9, 1, 9, tzinfo=timezone.utc)
        rows = [MarketRow(start + timedelta(minutes=i), 100+i, 101+i, 99+i,
                          1000, 10, 1, 0, 0, 0, 0, "bad", "censored")
                for i in range(10)]
        self.assertEqual([], build_samples(rows, window=5, forward_horizon=2))

    def test_reduced_model_is_shadow_only(self):
        model = ReducedShadowClassifier()
        model.fit([(ReducedFeatures(1, 2, 1, 2, 1, .8), Regime.LIQUID_DIRECTIONAL),
                   (ReducedFeatures(0, 1, .2, -1, 0, .1), Regime.SLOW_SIDEWAYS)])
        result = model.recommend(ReducedFeatures(1, 2, 1, 2, 1, .8))
        self.assertEqual("hold", result["effective_action"])

    def test_cutoff_is_learned_only_from_training_sessions(self):
        train = [EquityPoint("a", 600, 100), EquityPoint("a", 700, -20),
                 EquityPoint("b", 600, 120), EquityPoint("b", 700, 10)]
        policy = learn_cutoff(train, [600, 650], [100])
        self.assertEqual(("a", "b"), policy.training_sessions)
        test = [EquityPoint("c", 600, 110), EquityPoint("c", 700, -30),
                EquityPoint("d", 600, 500, "censored")]
        result = evaluate_cutoff(policy, test)
        self.assertEqual(110, result.protected_total)
        self.assertEqual(1, result.excluded_censored)

    def test_reconstructed_book_is_rejected_and_reported(self):
        header = ("timestamp,session,session_status,close,high,low,volume,"
                  "volume_provenance,aggression,aggression_provenance,spread_ticks,"
                  "spread_provenance,pnl_reais,peak_pnl_reais,consecutive_losses,data_age_ms\n")
        row = ("2026-09-30T09:00:00-03:00,s1,complete,100,101,99,10,independent,"
               "2,independent,1,reconstructed,0,0,0,10\n")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "market.csv"
            path.write_text(header + row, encoding="utf-8")
            coverage = inspect_csv(path)
            self.assertEqual({"unproven_provenance": 1}, coverage[0].abstention_reasons)
            with self.assertRaisesRegex(DatasetValidationError, "unproven_provenance"):
                load_csv(path)

    def test_missing_required_value_is_not_imputed(self):
        header = ("timestamp,session,session_status,close,high,low,volume,"
                  "volume_provenance,aggression,aggression_provenance,spread_ticks,"
                  "spread_provenance,pnl_reais,peak_pnl_reais,consecutive_losses,data_age_ms\n")
        row = ("2026-09-30T09:00:00-03:00,s1,complete,100,101,99,,independent,"
               "2,independent,1,independent,0,0,0,10\n")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "market.csv"
            path.write_text(header + row, encoding="utf-8")
            self.assertEqual(0, inspect_csv(path)[0].accepted)
            with self.assertRaisesRegex(DatasetValidationError, "missing_value"):
                load_csv(path)

    def test_inspector_rejects_domain_and_timezone_errors(self):
        header = ("timestamp,session,session_status,close,high,low,volume,"
                  "volume_provenance,aggression,aggression_provenance,spread_ticks,"
                  "spread_provenance,pnl_reais,peak_pnl_reais,consecutive_losses,data_age_ms\n")
        row = ("2026-09-30T09:00:00,s1,complete,105,101,99,-1,independent,"
               "2,independent,1,independent,0,0,-1,10\n")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "market.csv"
            path.write_text(header + row, encoding="utf-8")
            report = inspect_csv(path)[0]
            self.assertEqual(0, report.accepted)
            for reason in ("timezone_required", "invalid_ohlc", "negative_value",
                           "invalid_streak"):
                self.assertIn(reason, report.abstention_reasons)

    def test_fractional_streak_is_rejected(self):
        header = ("timestamp,session,session_status,close,high,low,volume,"
                  "volume_provenance,aggression,aggression_provenance,spread_ticks,"
                  "spread_provenance,pnl_reais,peak_pnl_reais,consecutive_losses,data_age_ms\n")
        row = ("2026-09-30T09:00:00-03:00,s1,complete,100,101,99,1,independent,"
               "2,independent,1,independent,0,0,1.5,10\n")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "market.csv"
            path.write_text(header + row, encoding="utf-8")
            with self.assertRaisesRegex(DatasetValidationError, "invalid_streak"):
                load_csv(path)

    def test_cutoff_rejects_overlap_and_non_posterior_test(self):
        policy = learn_cutoff([EquityPoint("2026-09-23", 600, 100),
                               EquityPoint("2026-09-23", 700, -20)], [600], [100])
        with self.assertRaisesRegex(ValueError, "overlap"):
            evaluate_cutoff(policy, [EquityPoint("2026-09-23", 600, 110)])
        with self.assertRaisesRegex(ValueError, "strictly posterior"):
            evaluate_cutoff(policy, [EquityPoint("2026-09-22", 600, 110)])

    def test_old_snapshot_is_stale_at_trade_time(self):
        from dataset import Sample
        start = datetime(2026, 9, 1, 9, tzinfo=timezone.utc)
        samples = [Sample(start, "s1", feature(2, .8, age=10), 100, 110)]
        trades = [Trade("s1", start + timedelta(minutes=60),
                        start + timedelta(minutes=61), 25.0)]
        result = compare(samples, trades, self.model(),
                         SimulatorPolicy(min_confidence=0, max_data_age_ms=1500))
        self.assertEqual(0, result.allowed)
        self.assertEqual(1, result.blocked)

    def test_audit_log_reopen_continues_chain_and_tamper_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "audit.jsonl"
            first = AuditLog(path)
            digest = first.append({"event": 1})
            reopened = AuditLog(path)
            self.assertEqual(digest, reopened.previous)
            reopened.append({"event": 2})
            lines = path.read_text(encoding="utf-8").splitlines()
            tampered = lines[0].replace('"event": 1', '"event": 9')
            path.write_text(tampered + "\n" + lines[1] + "\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "hash mismatch"):
                AuditLog(path)


if __name__ == "__main__":
    unittest.main()
