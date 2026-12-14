#!/usr/bin/env python3
"""Exportador sklearn -> manifesto JSON QF016B (sem fit aqui).

Recebe estimadores JA ajustados fora daqui (treino autorizado, sessoes
anteriores com embargo) e serializa parametros em JSON puro para
qf016b_frozen_model.load_manifest(manifest, expected_sha256_externo).
Nenhum fit/partial_fit e chamado: atributos fitted sao apenas lidos.
Split: sklearn desce a esquerda quando x[feature] <= threshold; a
inferencia frozen usa a mesma fronteira (paridade testada no limite).
"""
import hashlib
import json

from qf016b_frozen_model import (FEATURE_NAMES, FEATURE_SCHEMA_VERSION,
                                 MANIFEST_SCHEMA, ORIGINAL_CALENDAR,
                                 ORIGINAL_CALENDAR_ID, RF_HYPERPARAMETERS,
                                 RF_MAX_DEPTH, RF_N_ESTIMATORS,
                                 RIDGE_HYPERPARAMETERS, RIDGE_ALPHA,
                                 _canonical, calendar_hash, float32_value,
                                 load_manifest, manifest_hash, predict)

_REQUIRED_META = ("model_id", "asset", "scope", "training_sessions",
                  "embargo_sessions", "embargo_until_session", "cut_policy",
                  "training_data_sha256", "code_version", "created_at",
                  "calendar_id", "trading_calendar",
                  "expected_calendar_sha256")


def _base_manifest(model_type, meta, hyperparameters, parameters):
    missing = [f for f in _REQUIRED_META if f not in meta]
    if missing:
        raise ValueError(f"meta_ausente:{missing}")
    calendar = list(meta["trading_calendar"])
    m = {
        "manifest_schema": MANIFEST_SCHEMA,
        "feature_schema_version": FEATURE_SCHEMA_VERSION,
        "config_profile": meta.get("config_profile", "research_frozen"),
        "model_id": meta["model_id"], "model_type": model_type,
        "asset": meta["asset"], "scope": meta["scope"],
        "feature_names": list(FEATURE_NAMES[meta["scope"]]),
        "training_sessions": list(meta["training_sessions"]),
        "embargo_sessions": meta["embargo_sessions"],
        "embargo_until_session": meta["embargo_until_session"],
        "calendar_id": meta["calendar_id"], "trading_calendar": calendar,
        "calendar_sha256": calendar_hash(calendar),
        "cut_policy": meta["cut_policy"],
        "training_data_sha256": meta["training_data_sha256"],
        "code_version": meta["code_version"],
        "created_at": meta["created_at"],
        "sklearn_version": meta.get("sklearn_version") or _sklearn_version(),
        "hyperparameters": hyperparameters, "parameters": parameters,
    }
    # Valida fail-closed ja na exportacao; hash retornado e o pin externo.
    sha = manifest_hash(m)
    load_manifest(m, sha, meta["expected_calendar_sha256"],
                  allow_fixture=(m["config_profile"] == "fixture"))
    return m, sha


def _sklearn_version():
    import sklearn
    return sklearn.__version__


def _complete_params(estimator, expected, allow_n_estimators=False):
    params = estimator.get_params(deep=False)
    want = dict(expected)
    if allow_n_estimators:
        want["n_estimators"] = params.get("n_estimators")
    # JSON puro: tupla monotonic_cst viraria lista; original e None.
    if params != want:
        raise ValueError(f"hiperparametros_incompletos_ou_divergentes:{params}")
    return want


def export_ridge(scaler, ridge, meta):
    """StandardScaler+Ridge(alpha=10) ja ajustados -> (manifesto, sha)."""
    hyper = _complete_params(ridge, RIDGE_HYPERPARAMETERS)
    params = {
        "coefficients": [float(v) for v in ridge.coef_],
        "intercept": float(ridge.intercept_),
        "scaler_mean": [float(v) for v in scaler.mean_],
        "scaler_scale": [float(v) for v in scaler.scale_],
    }
    return _base_manifest("ridge", meta, hyper, params)


def _tree_json(estimator):
    tree = estimator.tree_

    def node(i):
        left, right = int(tree.children_left[i]), int(tree.children_right[i])
        if left == right == -1:
            return {"value": float(tree.value[i][0][0])}
        return {"feature": int(tree.feature[i]),
                "threshold": float(tree.threshold[i]),
                "left": node(left), "right": node(right)}

    return node(0)


def export_random_forest(forest, meta):
    """RandomForestRegressor ja ajustado -> (manifesto, sha).

    Perfil research_frozen exige a configuracao congelada original
    (100 arvores, max_depth=4); fixture menor so com profile explicito.
    """
    fixture = meta.get("config_profile", "research_frozen") == "fixture"
    hyper = _complete_params(forest, RF_HYPERPARAMETERS,
                             allow_n_estimators=fixture)
    n = hyper["n_estimators"]
    trees = [_tree_json(e) for e in forest.estimators_]
    if len(trees) != n:
        raise ValueError("rf_arvores_divergentes")
    return _base_manifest("random_forest", meta, hyper, {"trees": trees})


def _self_test():
    """Paridade numerica sintetico (fit so da fixture, nao avaliacao)."""
    import unittest
    from types import SimpleNamespace

    try:
        from sklearn.ensemble import RandomForestRegressor
        from sklearn.linear_model import Ridge
        from sklearn.preprocessing import StandardScaler
    except ImportError:
        print("sklearn ausente: paridade NAO executada")
        return 2

    calendar = list(ORIGINAL_CALENDAR["WIN"])
    meta = dict(model_id="fixture-export", asset="WIN", scope="mini",
                training_sessions=calendar[:5], embargo_sessions=1,
                embargo_until_session=calendar[6], cut_policy="gt_0",
                training_data_sha256="0" * 64, code_version="fixture",
                created_at="2026-12-08T00:00:00-03:00",
                calendar_id=ORIGINAL_CALENDAR_ID,
                trading_calendar=calendar,
                expected_calendar_sha256=calendar_hash(calendar))
    # x[3]=side constante 1; x[0] em {0,1} -> split exato em 0.5 e
    # fronteira testada com x[0]=threshold de cada arvore exportada.
    X = [[float(i % 2), 0, 0, 1] + [0.0] * 10 for i in range(40)]
    y = [3.0 * row[0] - 1.0 for row in X]

    def record(x):
        return SimpleNamespace(
            valid=True, schema_version=FEATURE_SCHEMA_VERSION, asset="WIN",
            session=calendar[6], side=1, record_id="parity",
            mini_features=tuple(x), paired_features=None)

    class T(unittest.TestCase):
        def test_ridge_parity(self):
            scaler = StandardScaler().fit(X)
            ridge = Ridge(alpha=RIDGE_ALPHA).fit(scaler.transform(X), y)
            manifest, sha = export_ridge(scaler, ridge, meta)
            model = load_manifest(manifest, sha, calendar_hash(calendar))
            for row in (X[0], X[1]):
                expected = float(ridge.predict(scaler.transform([row]))[0])
                got = predict(model, record(row)).predicted_net_brl
                self.assertAlmostEqual(got, expected, places=12)

        def test_rf100_parity_and_split_boundary(self):
            forest = RandomForestRegressor(**RF_HYPERPARAMETERS).fit(X, y)
            manifest, sha = export_random_forest(forest, meta)
            model = load_manifest(manifest, sha, calendar_hash(calendar))
            thresholds = sorted({t["threshold"] for t in
                                 manifest["parameters"]["trees"]
                                 if "threshold" in t})
            import math, struct
            def f32_neighbor(v, step):
                bits = struct.unpack("<i", struct.pack("<f", v))[0] + step
                return struct.unpack("<f", struct.pack("<i", bits))[0]
            vals = [0.0, 1.0]
            for t in thresholds:  # threshold, vizinhos f64 e f32
                vals += [t, math.nextafter(t, math.inf),
                         math.nextafter(t, -math.inf),
                         f32_neighbor(float32_value(t), 1),
                         f32_neighbor(float32_value(t), -1)]
            probes = [[v, 0, 0, 1] + [0.0] * 10 for v in vals]
            for row in probes:  # x==threshold e vizinhos: cast f32 do sklearn
                expected = float(forest.predict([row])[0])
                got = predict(model, record(row)).predicted_net_brl
                self.assertAlmostEqual(got, expected, places=12)

        def test_rf_overflow_abstains_not_parity(self):
            forest = RandomForestRegressor(**RF_HYPERPARAMETERS).fit(X, y)
            manifest, sha = export_random_forest(forest, meta)
            model = load_manifest(manifest, sha, calendar_hash(calendar))
            p = predict(model, record([1e39, 0, 0, 1] + [0.0] * 10))
            self.assertEqual((p.decision, p.reasons),
                             ("ABSTAIN", ("feature_overflow_float32",)))

        def test_fixture_rf_rejected_as_research(self):
            small = RandomForestRegressor(
                **{**RF_HYPERPARAMETERS, "n_estimators": 2}).fit(X, y)
            with self.assertRaises(ValueError):
                export_random_forest(small, meta)

    result = unittest.TextTestRunner(verbosity=2).run(
        unittest.defaultTestLoader.loadTestsFromTestCase(T))
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(_self_test())
