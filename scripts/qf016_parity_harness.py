#!/usr/bin/env python3
"""Paridade explicita do motor congelado QF016B (offline, sem ordens).

Chat 7721841930: entrypoint real identificado e chamado diretamente --
qf016b_frozen_model.load_manifest() + qf016b_frozen_model.predict(),
manifest_schema qf016b-frozen-model-v3, feature_schema qf016-features-v1,
escopo paired (27 features). Nao e callback generico: o harness importa
o motor congelado, valida expected COMPLETO (nomes na ordem, vetor 27,
predicted_net_brl, probability, decision) e compara dois caminhos de
inferencia do MESMO entrypoint (registro direto vs registro apos
round-trip JSON) com tolerancia documentada.

Probabilidade: o QF016B congelado e regressor de markout liquido
(predicted_net_brl); ele NAO emite probabilidade calibrada. O campo
probability do expected e, portanto, None explicito -- inventar um
numero seria falsa paridade. A probabilidade do classificador QF-008
(profit_rf_confidence.fit/predict_proba) nao tem artefato congelado.

Fixture: manifesto Ridge sintetico declarado (config_profile=fixture,
allow_fixture=True), calendario original WIN, coeficientes conhecidos;
expected literal calculado a mao: intercept 1.25
+ 2.0*(0.75-0.25)/0.5 + 0.5*1 + (-1.0)*0.25 = 3.5 BRL;
cut gt_1tick (WIN 1 tick = R$1) => ACCEPT. Sem fit, sem dados reais,
sem PnL, sem superficie de ordem.
"""
import json
import math
from types import SimpleNamespace

import qf016b_frozen_model as frozen

ENTRYPOINT = {
    "module": "qf016b_frozen_model",
    "load": "load_manifest(manifest, expected_sha256, "
            "expected_calendar_sha256, allow_fixture=True)",
    "predict": "predict(model, record) -> Prediction",
    "manifest_schema": frozen.MANIFEST_SCHEMA,
    "feature_schema_version": frozen.FEATURE_SCHEMA_VERSION,
    "scope": "paired",
    "n_features": 27,
    "output": "decision ACCEPT/REJECT/ABSTAIN + predicted_net_brl "
              "(markout proxy); probability=None (regressor, nao "
              "classificador calibrado)",
}
# Tolerancia de paridade numerica entre os dois caminhos (float64 JSON
# round-trip e exato; a tolerancia cobre apenas reordenacao de soma).
ABS_TOL = 1e-12
REL_TOL = 1e-12

# Mapa exato das 27 features: fonte/formula/janela do codigo original
# profit_rf_confidence.base/history (blob 05b11179849bfbc58647f47ab35745acdb915dc9,
# research/qf-core-recovery) sobre bins de 10s de profit_rf_pilot.scan
# (blob ce45ff4024771919d525f15ccb06ac04a2690093; START=09:15, END=14:00
# America/Sao_Paulo; lote grande mini=250, cheio=100). Bin a=[buy, sell,
# buy_large, sell_large] em contratos agressores no bin [k, k+10s);
# decisao em k+11s. MT5 nao supre nenhuma: sem agressor/book validados.
_BIN = "bin 10s [k,k+10) do tape original (scan), decisao k+11s"
_SRC_BASE = "profit_rf_confidence.base(a,side)"
_SRC_HIST = "profit_rf_confidence.history(bins,k,side)"


def _feature_map():
    rows = []
    for prefix, tape in (("mini", "mini WIN/WDO, lote>=250"),
                         ("full", "cheio IND/DOL, lote>=100")):
        rows += [
            (f"{prefix}_imbalance_aligned", _SRC_BASE,
             "side*(buy-sell)/(buy+sell)", "adimensional [-1,1]", _BIN),
            (f"{prefix}_log_total", _SRC_BASE,
             "log1p(buy+sell)", "log(contratos)", _BIN),
            (f"{prefix}_large_lot_imbalance_aligned", _SRC_BASE,
             "side*(buy_large-sell_large)/(buy+sell)",
             "adimensional [-1,1]", _BIN),
        ]
        if prefix == "mini":
            rows.append(("side", "qf016_feature_adapter.feature_record",
                         "+1 se buy>sell no bin mini k, senao -1 "
                         "(candidatura |buy-sell|*5>=buy+sell)",
                         "sinal", _BIN))
        rows.append((f"{prefix}_hist_log_speed_current", _SRC_HIST,
                     "log1p((buy+sell)_k/10)", "log(contratos/s)", _BIN))
        for lag in (1, 2):
            w = f"bin k-{10*lag}s [k-{10*lag},k-{10*lag-10})"
            rows += [
                (f"{prefix}_hist_present_{lag}", _SRC_HIST,
                 f"1 se bin k-{10*lag}s presente, senao 0",
                 "indicador", w),
                (f"{prefix}_hist_imbalance_{lag}", _SRC_HIST,
                 f"side*(buy-sell)/(buy+sell) em k-{10*lag}s; "
                 "0 se ausente ou total zero", "adimensional [-1,1]", w),
                (f"{prefix}_hist_log_speed_{lag}", _SRC_HIST,
                 f"log1p((buy+sell)_k-{10*lag}/10); 0 se ausente",
                 "log(contratos/s)", w),
                (f"{prefix}_hist_speed_delta_{lag}", _SRC_HIST,
                 "hist_log_speed_current - hist_log_speed_"
                 f"{lag} se presente, senao 0", "log(contratos/s)",
                 f"k vs k-{10*lag}s"),
            ]
        rows.append((f"{prefix}_hist_persistence", _SRC_HIST,
                     "n. de bins contiguos k,k-10,k-20 presentes com "
                     "imbalance alinhado >0 (para no primeiro ausente/"
                     "nao-positivo)", "contagem 0..3",
                     "bins k,k-10,k-20"))
    names = list(frozen.FEATURE_NAMES["paired"])
    assert [r[0] for r in rows] == names, [r[0] for r in rows]
    return tuple(
        {"index": i, "feature": name, "available_from_mt5": False,
         "tape": "mini" if i < 14 else "full",
         "source": source, "formula": formula, "unit": unit,
         "window": window}
        for i, (name, source, formula, unit, window) in enumerate(rows))


QF016_FEATURE_MAP = _feature_map()

# Vetor paired fixo (ordem FEATURE_NAMES["paired"]); valores plausiveis
# de fixture, nao dados de mercado.
FIXTURE_VECTOR = (
    0.75, 6.0, 0.25, 1,          # mini base + side
    3.0,                         # mini hist_log_speed_current
    1, 0.5, 2.5, 0.5,            # mini lag1
    1, 0.25, 2.0, 1.0,           # mini lag2
    3,                           # mini persistence
    0.25, 7.0, 0.1,              # full base
    3.5,                         # full hist_log_speed_current
    1, 0.2, 3.0, 0.5,            # full lag1
    0, 0.0, 0.0, 0.0,            # full lag2 ausente
    2,                           # full persistence
)
assert len(FIXTURE_VECTOR) == 27

FIXTURE_EXPECTED = {
    "feature_names": list(frozen.FEATURE_NAMES["paired"]),
    "vector": list(FIXTURE_VECTOR),
    "predicted_net_brl": 3.5,    # literal, calculado no docstring
    "probability": None,         # regressor: sem probabilidade
    "decision": "ACCEPT",        # 3.5 > 1 tick WIN (R$1), gt_1tick
}


def fixture_manifest():
    coef = [0.0] * 27
    coef[0], coef[3], coef[14] = 2.0, 0.5, -1.0
    mean = [0.0] * 27
    mean[0] = 0.25
    scale = [1.0] * 27
    scale[0] = 0.5
    calendar = list(frozen.ORIGINAL_CALENDAR["WIN"])
    m = {
        "manifest_schema": frozen.MANIFEST_SCHEMA,
        "feature_schema_version": frozen.FEATURE_SCHEMA_VERSION,
        "model_id": "qf016b-ridge-paired-parity-fixture",
        "model_type": "ridge", "asset": "WIN", "scope": "paired",
        "feature_names": list(frozen.FEATURE_NAMES["paired"]),
        "config_profile": "fixture",
        "calendar_id": frozen.ORIGINAL_CALENDAR_ID,
        "trading_calendar": calendar,
        "calendar_sha256": frozen.calendar_hash(calendar),
        "training_sessions": calendar[:5],
        "embargo_sessions": 1,
        "embargo_until_session": calendar[6],  # calendar[5]=embargo
        "cut_policy": "gt_1tick",
        "training_data_sha256": "0" * 64,
        "code_version": "parity-fixture", "sklearn_version": "fixture",
        "created_at": "2026-12-14T00:00:00-03:00",
        "hyperparameters": dict(frozen.RIDGE_HYPERPARAMETERS),
        "parameters": {"coefficients": coef, "intercept": 1.25,
                       "scaler_mean": mean, "scaler_scale": scale},
    }
    m["manifest_sha256"] = frozen.manifest_hash(m)
    return m


def _record(vector, session):
    return SimpleNamespace(
        valid=True, schema_version=frozen.FEATURE_SCHEMA_VERSION,
        asset="WIN", session=session, side=int(vector[3]),
        record_id="parity-fixture-record",
        mini_features=tuple(vector[:14]),
        paired_features=tuple(vector))


def _validate_expected(expected):
    """Expected completo ou ValueError; nada de match vazio."""
    if not isinstance(expected, dict):
        raise ValueError("expected_ausente")
    required = {"feature_names", "vector", "predicted_net_brl",
                "probability", "decision"}
    if set(expected) != required:
        raise ValueError(f"expected_incompleto:{sorted(required-set(expected))}"
                         f"/extras:{sorted(set(expected)-required)}")
    if expected["feature_names"] != list(frozen.FEATURE_NAMES["paired"]):
        raise ValueError("expected_feature_names_ordem_divergente")
    v = expected["vector"]
    if (not isinstance(v, (list, tuple)) or len(v) != 27
            or any(isinstance(x, bool) or not isinstance(x, (int, float))
                   or not math.isfinite(x) for x in v)):
        raise ValueError("expected_vetor27_invalido")
    if v[3] not in (1, -1):
        raise ValueError("expected_side_invalido")
    p = expected["predicted_net_brl"]
    if isinstance(p, bool) or not isinstance(p, (int, float)) \
            or not math.isfinite(p):
        raise ValueError("expected_predicted_net_invalido")
    prob = expected["probability"]
    if prob is not None and (isinstance(prob, bool)
                             or not isinstance(prob, (int, float))
                             or not 0.0 <= prob <= 1.0):
        raise ValueError("expected_probability_invalida")
    if expected["decision"] not in ("ACCEPT", "REJECT", "ABSTAIN"):
        raise ValueError("expected_decision_invalida")
    return expected


def _outcome(pred):
    return {"decision": pred.decision,
            "predicted_net_brl": pred.predicted_net_brl,
            "probability": None,  # entrypoint real nao emite probabilidade
            "pass_cut_0": pred.pass_cut_0,
            "pass_cut_1tick": pred.pass_cut_1tick,
            "model_id": pred.model_id, "model_sha256": pred.model_sha256}


def parity_check(expected=FIXTURE_EXPECTED, *, manifest=None,
                 abs_tol=ABS_TOL, rel_tol=REL_TOL):
    """Dois caminhos do entrypoint congelado vs expected completo.

    Caminho A: registro direto. Caminho B: mesmo vetor apos round-trip
    JSON (serializacao do adaptador). Ambos chamam frozen.predict.
    """
    _validate_expected(expected)
    if abs_tol < 0 or rel_tol < 0:
        raise ValueError("tolerancia_invalida")
    m = fixture_manifest() if manifest is None else manifest
    model = frozen.load_manifest(
        m, frozen.manifest_hash(m),
        frozen.calendar_hash(m["trading_calendar"]), allow_fixture=True)
    session = model.trading_calendar[-1]
    vector = list(expected["vector"])
    direct = _outcome(frozen.predict(model, _record(vector, session)))
    roundtrip = json.loads(json.dumps(
        {"vector": vector, "session": session}))
    via_json = _outcome(frozen.predict(
        model, _record(roundtrip["vector"], roundtrip["session"])))
    diffs = []
    for label, out in (("direct", direct), ("json_roundtrip", via_json)):
        if out["decision"] != expected["decision"]:
            diffs.append(f"{label}.decision")
        if out["probability"] != expected["probability"]:
            diffs.append(f"{label}.probability")
        if not math.isclose(out["predicted_net_brl"],
                            expected["predicted_net_brl"],
                            abs_tol=abs_tol, rel_tol=rel_tol):
            diffs.append(f"{label}.predicted_net_brl")
    if not math.isclose(direct["predicted_net_brl"],
                        via_json["predicted_net_brl"],
                        abs_tol=abs_tol, rel_tol=rel_tol):
        diffs.append("direct_vs_json.predicted_net_brl")
    return {"entrypoint": ENTRYPOINT, "abs_tol": abs_tol,
            "rel_tol": rel_tol, "expected": expected,
            "direct": direct, "json_roundtrip": via_json,
            "diffs": tuple(diffs), "match": not diffs,
            "order": None, "executable": False}


def _self_test():
    import unittest

    class T(unittest.TestCase):
        def test_paridade_vetor27(self):
            r = parity_check()
            self.assertTrue(r["match"], r["diffs"])
            self.assertEqual(r["direct"]["predicted_net_brl"], 3.5)
            self.assertEqual(r["direct"]["decision"], "ACCEPT")
            self.assertIsNone(r["direct"]["probability"])
            self.assertEqual(len(r["expected"]["vector"]), 27)

        def test_expected_completo_obrigatorio(self):
            for bad in (None, {}, {"decision": "ACCEPT"},
                        {**FIXTURE_EXPECTED, "vector": [0.0] * 26},
                        {**FIXTURE_EXPECTED,
                         "feature_names": list(reversed(
                             FIXTURE_EXPECTED["feature_names"]))},
                        {**FIXTURE_EXPECTED, "probability": 0.9}):
                if bad is not None and bad.get("probability") == 0.9:
                    # probabilidade inventada nao casa com o entrypoint
                    self.assertFalse(parity_check(bad)["match"])
                    continue
                with self.assertRaises(ValueError):
                    parity_check(bad)

        def test_mapa_fontes_formulas_janelas(self):
            self.assertEqual(len(QF016_FEATURE_MAP), 27)
            self.assertEqual([r["feature"] for r in QF016_FEATURE_MAP],
                             list(frozen.FEATURE_NAMES["paired"]))
            for row in QF016_FEATURE_MAP:
                self.assertFalse(row["available_from_mt5"])
                for k in ("source", "formula", "unit", "window"):
                    self.assertTrue(row[k], (row["feature"], k))
            self.assertIn("log1p", QF016_FEATURE_MAP[1]["formula"])
            self.assertIn("k-20", QF016_FEATURE_MAP[25]["window"])

        def test_tolerancia_documentada(self):
            near = {**FIXTURE_EXPECTED,
                    "predicted_net_brl": 3.5 + 5e-13}
            self.assertTrue(parity_check(near)["match"])
            far = {**FIXTURE_EXPECTED, "predicted_net_brl": 3.5 + 1e-9}
            self.assertFalse(parity_check(far)["match"])

        def test_no_order_surface(self):
            for name in ("order_send", "buy", "sell", "submit",
                         "execute", "fit"):
                self.assertNotIn(name, globals())

    result = unittest.TextTestRunner(verbosity=2).run(
        unittest.defaultTestLoader.loadTestsFromTestCase(T))
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(_self_test())
