#!/usr/bin/env python3
"""QF016B frozen model interface: Ridge/RF inference only, never fit.

Issue #3 (ordens 7686634545 / 7697292732 / 7697482525): interface de
decisao para modelo QF016B JA treinado e congelado. Este modulo:

  - NAO treina, NAO ajusta, NAO avalia PnL: nao existe fit/train/evaluate
    aqui. Treino acontece fora, somente em sessoes anteriores com embargo
    de uma sessao (desenho congelado QF016B), e o resultado entra como
    manifesto versionado com hash;
  - NAO usa pickle/joblib (desserializacao arbitraria): parametros sao
    JSON puro -- Ridge = coeficientes + scaler (padronizacao train-only);
    RandomForest = arvores serializadas como nos {feature, threshold,
    left, right} / {value}, percorridas aqui;
  - valida manifesto fail-closed: schema de features, escopo mini(14)/
    paired(27), asset, hiperparametros congelados (Ridge alpha=10;
    RF n_estimators confere com as arvores, max_depth<=4), sessoes de
    treino (>=5, ordenadas, unicas), embargo >=1 sessao e
    embargo_until_session posterior ao treino, hash canonico SHA-256;
  - predict(record) abstem (nunca imputa) se: registro invalido, asset/
    schema/escopo divergentes, sessao de treino ou anterior ao fim do
    embargo, vetor nao-finito ou lado inconsistente;
  - saida e predicao de net markout esperado (proxy VWAP QF016, NAO fill
    executavel) + cortes originais fixos >0 e >1 tick. Nenhum plano de
    gate e gerado a partir de markout proxy.
"""
import ast
import hashlib
import json
import math
import os
import struct
from types import MappingProxyType
from dataclasses import dataclass
from datetime import date

MANIFEST_SCHEMA = "qf016b-frozen-model-v3"
FEATURE_SCHEMA_VERSION = "qf016-features-v1"
SCOPE_SIZE = {"mini": 14, "paired": 27}
TICK_BRL = {"WIN": 1.0, "WDO": 5.0}      # 1 tick: WIN 5pts*0.20; WDO 0.5*10
RIDGE_ALPHA = 10.0                        # desenho congelado QF016B
RF_MAX_DEPTH = 4                          # qf016_cost_aware_rf original
RF_N_ESTIMATORS = 100                     # configuracao de pesquisa congelada
MIN_TRAINING_SESSIONS = 5
EMBARGO_SESSIONS = 1  # fixo: uma sessao registrada excluida (original)
CUT_POLICIES = ("gt_0", "gt_1tick")
# Calendario original profit_rf_multiday.CALENDAR (referencia externa):
_NOV = tuple(f"2026-11-{d:02d}" for d in
             (11, 12, 13, 16, 17, 18, 19, 23, 24, 25, 26, 27, 30))
_DEC = tuple(f"2026-12-{d:02d}" for d in (1, 2, 3, 4, 7, 8, 9, 10, 11))
ORIGINAL_CALENDAR = {"WIN": _DEC, "WDO": _NOV + _DEC}
ORIGINAL_CALENDAR_ID = "profit_rf_multiday.CALENDAR@a24e9261"
# Hiperparametros COMPLETOS originais (qf016b_baseline_embargo.evaluate):
RIDGE_HYPERPARAMETERS = {
    "alpha": RIDGE_ALPHA, "fit_intercept": True, "copy_X": True,
    "max_iter": None, "tol": 0.0001, "solver": "auto",
    "positive": False, "random_state": None}
RF_HYPERPARAMETERS = {
    "n_estimators": RF_N_ESTIMATORS, "criterion": "squared_error",
    "max_depth": RF_MAX_DEPTH, "min_samples_split": 2,
    "min_samples_leaf": 30, "min_weight_fraction_leaf": 0.0,
    "max_features": 1.0, "max_leaf_nodes": None,
    "min_impurity_decrease": 0.0, "bootstrap": True,
    "oob_score": False, "n_jobs": 2, "random_state": 42, "verbose": 0,
    "warm_start": False, "categorical_features": None,
    "ccp_alpha": 0.0,
    "max_samples": None, "monotonic_cst": None}
FLOAT32_MAX = 3.4028234663852886e38


def _adapter_feature_names():
    """Ordem exata lida (AST, sem executar) do adaptador QF016 ao lado.

    Importar o adaptador executaria os modulos originais de tape; ler as
    constantes _BASE_NAMES/_HISTORY_NAMES da fonte mantem uma unica fonte
    de verdade para a ordem sem efeito colateral. Ausente/divergente =
    fail-closed na importacao deste modulo.
    """
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                        "qf016_feature_adapter.py")
    tree = ast.parse(open(path, encoding="utf-8").read())
    consts = {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and \
                isinstance(node.targets[0], ast.Name) and \
                node.targets[0].id in ("_BASE_NAMES", "_HISTORY_NAMES",
                                       "FEATURE_SCHEMA_VERSION"):
            consts[node.targets[0].id] = ast.literal_eval(node.value)
    if consts.get("FEATURE_SCHEMA_VERSION") != FEATURE_SCHEMA_VERSION:
        raise ValueError("feature_schema_adapter_divergente")
    base, hist = consts["_BASE_NAMES"], consts["_HISTORY_NAMES"]
    mini = tuple([f"mini_{n}" for n in base] + ["side"]
                 + [f"mini_{n}" for n in hist])
    paired = mini + tuple([f"full_{n}" for n in base]
                          + [f"full_{n}" for n in hist])
    if len(mini) != 14 or len(paired) != 27 or mini[3] != "side":
        raise ValueError("feature_schema_adapter_invalido")
    return {"mini": mini, "paired": paired}


FEATURE_NAMES = _adapter_feature_names()


def _deep_freeze(obj):
    if isinstance(obj, dict):
        return MappingProxyType({k: _deep_freeze(v) for k, v in obj.items()})
    if isinstance(obj, list):
        return tuple(_deep_freeze(v) for v in obj)
    return obj


def _canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=True).encode()


def manifest_hash(manifest_dict):
    """SHA-256 canonico do manifesto sem o campo manifest_sha256."""
    body = {k: v for k, v in manifest_dict.items()
            if k != "manifest_sha256"}
    return hashlib.sha256(_canonical(body)).hexdigest()


def calendar_hash(calendar):
    return hashlib.sha256(_canonical(list(calendar))).hexdigest()


def float32_value(v):
    """Arredonda como o cast float32 do sklearn; None em overflow.

    A arvore do sklearn percorre X convertido a float32 (DTYPE) e
    compara com threshold float64. Sem este cast, vizinhos f64 de um
    threshold nao representavel caem do lado errado.
    """
    try:
        out = struct.unpack("<f", struct.pack("<f", float(v)))[0]
    except (OverflowError, struct.error):
        return None
    return out if math.isfinite(out) else None


def _is_num(v):
    return type(v) in (int, float) and math.isfinite(v)


def _session_ok(s):
    if not isinstance(s, str):
        return False
    try:
        d = date.fromisoformat(s)
    except ValueError:
        return False
    return d.isoformat() == s and d.weekday() < 5


def _validate_tree(node, n_features, depth=0):
    if depth > RF_MAX_DEPTH or not isinstance(node, dict):
        raise ValueError("arvore_invalida")
    if set(node) == {"value"}:
        if not _is_num(node["value"]):
            raise ValueError("arvore_invalida")
        return
    if set(node) != {"feature", "threshold", "left", "right"}:
        raise ValueError("arvore_invalida")
    if (type(node["feature"]) is not int
            or not 0 <= node["feature"] < n_features
            or not _is_num(node["threshold"])
            or abs(node["threshold"]) > FLOAT32_MAX):
        raise ValueError("arvore_invalida")
    _validate_tree(node["left"], n_features, depth + 1)
    _validate_tree(node["right"], n_features, depth + 1)


@dataclass(frozen=True)
class FrozenModel:
    manifest: object        # MappingProxyType profundo (imutavel)
    is_fixture: bool
    trading_calendar: tuple
    model_id: str
    model_type: str         # "ridge" | "random_forest"
    asset: str
    scope: str              # "mini" | "paired"
    feature_names: tuple
    training_sessions: tuple
    embargo_until_session: str
    cut_policy: str
    sha256: str

    @property
    def n_features(self):
        return SCOPE_SIZE[self.scope]


def load_manifest(manifest_dict, expected_sha256,
                  expected_calendar_sha256, allow_fixture=False):
    """Valida manifesto de modelo congelado ou levanta ValueError.

    Nao treina nada: apenas confere schema/hash/proveniencia/embargo e
    parametros ja ajustados fora daqui.
    """
    if not isinstance(manifest_dict, dict):
        raise ValueError("manifesto_invalido")
    m = json.loads(_canonical(manifest_dict))  # copia profunda JSON puro
    if m.get("manifest_schema") != MANIFEST_SCHEMA:
        raise ValueError("manifest_schema_desconhecido")
    if m.get("feature_schema_version") != FEATURE_SCHEMA_VERSION:
        raise ValueError("feature_schema_divergente")
    # Identidade do artefato vem de fora: hash pinado pelo chamador
    # (registro/CI), nunca apenas autodeclarado no manifesto.
    if (not isinstance(expected_sha256, str)
            or len(expected_sha256) != 64
            or expected_sha256 != manifest_hash(m)):
        raise ValueError("manifest_hash_externo_divergente")
    declared = expected_sha256
    profile = m.get("config_profile", "research_frozen")
    if profile not in ("research_frozen", "fixture"):
        raise ValueError("config_profile_desconhecido")
    if profile == "fixture" and not allow_fixture:
        raise ValueError("fixture_nao_autorizada")
    model_type, asset, scope = (m.get("model_type"), m.get("asset"),
                                m.get("scope"))
    if model_type not in ("ridge", "random_forest"):
        raise ValueError("model_type_desconhecido")
    if asset not in TICK_BRL or scope not in SCOPE_SIZE:
        raise ValueError("asset_ou_escopo_desconhecido")
    if not isinstance(m.get("model_id"), str) or not m["model_id"]:
        raise ValueError("model_id_ausente")
    if m.get("cut_policy") not in CUT_POLICIES:
        raise ValueError("cut_policy_desconhecida")
    names = m.get("feature_names")
    if names != list(FEATURE_NAMES[scope]):
        raise ValueError("feature_names_ordem_divergente")
    # proveniencia de treino + embargo (desenho congelado QF016B)
    sessions = m.get("training_sessions")
    if (not isinstance(sessions, list)
            or len(sessions) < MIN_TRAINING_SESSIONS
            or sessions != sorted(set(sessions))
            or not all(_session_ok(s) for s in sessions)):
        raise ValueError("training_sessions_invalidas")
    embargo = m.get("embargo_sessions")
    if type(embargo) is not int or embargo != EMBARGO_SESSIONS:
        raise ValueError("embargo_nao_fixo_1_sessao")
    until = m.get("embargo_until_session")
    if not _session_ok(until) or until <= sessions[-1]:
        raise ValueError("embargo_until_invalido")
    calendar = m.get("trading_calendar")
    if (not isinstance(calendar, list) or not calendar
            or calendar != sorted(set(calendar))
            or not all(_session_ok(d) for d in calendar)
            or not isinstance(m.get("calendar_id"), str)
            or not m["calendar_id"]
            or m.get("calendar_sha256") != calendar_hash(calendar)
            or expected_calendar_sha256 != calendar_hash(calendar)):
        raise ValueError("calendario_referencia_externa_divergente")
    if profile == "research_frozen" and (
            tuple(calendar) != ORIGINAL_CALENDAR[asset]
            or m.get("calendar_id") != ORIGINAL_CALENDAR_ID):
        raise ValueError("calendario_original_divergente")
    if any(d not in calendar for d in sessions) or until not in calendar:
        raise ValueError("sessao_fora_do_calendario")
    # Embargo exato em pregoes do calendario: sessoes estritamente entre
    # a ultima de treino e a primeira elegivel.
    gap = calendar.index(until) - calendar.index(sessions[-1]) - 1
    if gap != embargo:
        raise ValueError("embargo_contagem_divergente")
    for field in ("training_data_sha256", "code_version", "created_at",
                  "sklearn_version"):
        if not isinstance(m.get(field), str) or not m[field]:
            raise ValueError(f"proveniencia_ausente:{field}")
    params = m.get("parameters")
    if not isinstance(params, dict):
        raise ValueError("parameters_ausentes")
    n = SCOPE_SIZE[scope]
    if model_type == "ridge":
        if m.get("hyperparameters") != RIDGE_HYPERPARAMETERS:
            raise ValueError("ridge_hiperparametros_fora_do_congelado")
        for field in ("coefficients", "scaler_mean", "scaler_scale"):
            v = params.get(field)
            if (not isinstance(v, list) or len(v) != n
                    or not all(_is_num(x) for x in v)):
                raise ValueError(f"ridge_{field}_invalido")
        if any(x <= 0 for x in params["scaler_scale"]):
            raise ValueError("ridge_scaler_scale_invalido")
        if not _is_num(params.get("intercept")):
            raise ValueError("ridge_intercept_invalido")
    else:
        hyper = m.get("hyperparameters") or {}
        trees = params.get("trees")
        expected_hyper = dict(RF_HYPERPARAMETERS)
        if profile == "fixture":  # so o numero de arvores pode diferir
            expected_hyper["n_estimators"] = hyper.get("n_estimators")
        if (hyper != expected_hyper
                or type(hyper.get("n_estimators")) is not int
                or hyper["n_estimators"] < 1
                or not isinstance(trees, list)
                or len(trees) != hyper["n_estimators"]):
            raise ValueError("rf_hiperparametros_invalidos")
        for tree in trees:
            _validate_tree(tree, n)
    return FrozenModel(
        manifest=_deep_freeze(m), is_fixture=(profile == "fixture"),
        trading_calendar=tuple(calendar),
        model_id=m["model_id"], model_type=model_type,
        asset=asset, scope=scope, feature_names=tuple(names),
        training_sessions=tuple(sessions), embargo_until_session=until,
        cut_policy=m["cut_policy"], sha256=declared)


@dataclass(frozen=True)
class Prediction:
    decision: str               # "ACCEPT" | "REJECT" | "ABSTAIN"
    reasons: tuple
    predicted_net_brl: float    # None em abstinencia; markout proxy
    pass_cut_0: bool
    pass_cut_1tick: bool
    model_id: str
    model_sha256: str
    record_id: str


def _abstain(model, record, *reasons):
    return Prediction("ABSTAIN", tuple(reasons), None, False, False,
                      model.model_id, model.sha256,
                      getattr(record, "record_id", None))


def _tree_value(node, x):
    while "value" not in node:
        node = node["left"] if x[node["feature"]] <= node["threshold"] \
            else node["right"]
    return float(node["value"])


def predict(model, record):
    """Predicao frozen sobre FeatureRecord do adaptador QF016.

    Abstinencia fail-closed; nunca fit, nunca label, nunca plano de gate.
    """
    if not isinstance(model, FrozenModel):
        raise ValueError("modelo_nao_congelado_validado")
    if getattr(record, "valid", None) is not True:
        return _abstain(model, record, "registro_invalido_ou_abstinencia")
    if getattr(record, "schema_version", None) != FEATURE_SCHEMA_VERSION:
        return _abstain(model, record, "feature_schema_divergente")
    if getattr(record, "asset", None) != model.asset:
        return _abstain(model, record, "asset_divergente")
    session = getattr(record, "session", None)
    if not _session_ok(session):
        return _abstain(model, record, "sessao_invalida")
    if session not in model.trading_calendar:
        return _abstain(model, record, "sessao_fora_do_calendario")
    if session in model.training_sessions:
        return _abstain(model, record, "sessao_de_treino")
    if session < model.embargo_until_session:
        return _abstain(model, record, "dentro_do_embargo")
    x = getattr(record, f"{model.scope}_features", None)
    if (not isinstance(x, (list, tuple)) or len(x) != model.n_features
            or not all(_is_num(v) for v in x)):
        return _abstain(model, record, "vetor_incompativel")
    if x[3] != getattr(record, "side", None) or x[3] not in (1, -1):
        return _abstain(model, record, "lado_inconsistente")
    params = model.manifest["parameters"]
    if model.model_type == "ridge":
        pred = params["intercept"] + sum(
            c * (v - mu) / sd for c, v, mu, sd in zip(
                params["coefficients"], x, params["scaler_mean"],
                params["scaler_scale"]))
    else:
        x32 = [float32_value(v) for v in x]
        if any(v is None for v in x32):
            return _abstain(model, record, "feature_overflow_float32")
        pred = sum(_tree_value(t, x32) for t in params["trees"]) \
            / len(params["trees"])
    if not math.isfinite(pred):
        return _abstain(model, record, "predicao_nao_finita")
    tick = TICK_BRL[model.asset]
    cut = 0.0 if model.cut_policy == "gt_0" else tick
    return Prediction(
        "ACCEPT" if pred > cut else "REJECT", (), float(pred),
        pred > 0.0, pred > tick, model.model_id, model.sha256,
        getattr(record, "record_id", None))


# --- self-test sintetico (sem fit, sem dados reais, sem PnL) -------------

def _names(scope):
    return list(FEATURE_NAMES[scope])


_CALENDAR = ["2026-11-02", "2026-11-03", "2026-11-04", "2026-11-05",
             "2026-11-06", "2026-11-09", "2026-11-10", "2026-11-11"]


def _load(m, **kw):
    return load_manifest(m, manifest_hash(m),
                         calendar_hash(m["trading_calendar"]), **kw)


def _manifest(model_type="ridge", scope="mini", asset="WIN", **over):
    n = SCOPE_SIZE[scope]
    m = {
        "manifest_schema": MANIFEST_SCHEMA,
        "feature_schema_version": FEATURE_SCHEMA_VERSION,
        "model_id": f"qf016b-{model_type}-{scope}-fixture",
        "model_type": model_type, "asset": asset, "scope": scope,
        "feature_names": _names(scope),
        "config_profile": "fixture",
        "calendar_id": "fixture-weekdays-2026-11",
        "trading_calendar": list(_CALENDAR),
        "calendar_sha256": hashlib.sha256(
            _canonical(_CALENDAR)).hexdigest(),
        "training_sessions": ["2026-11-02", "2026-11-03", "2026-11-04",
                              "2026-11-05", "2026-11-06"],
        "embargo_sessions": 1,
        "embargo_until_session": "2026-11-10",  # 11-09 = sessao de embargo
        "cut_policy": "gt_1tick",
        "training_data_sha256": "0" * 64,
        "code_version": "fixture", "created_at": "2026-11-07T00:00:00-03:00",
        "sklearn_version": "fixture",
        "hyperparameters": dict(RIDGE_HYPERPARAMETERS),
        "parameters": {"coefficients": [0.0] * n, "intercept": 2.0,
                       "scaler_mean": [0.0] * n, "scaler_scale": [1.0] * n},
    }
    if model_type == "random_forest":
        m["hyperparameters"] = {**RF_HYPERPARAMETERS, "n_estimators": 2}
        m["parameters"] = {"trees": [
            {"feature": 0, "threshold": 0.5,
             "left": {"value": -1.0}, "right": {"value": 3.0}},
            {"value": 1.0}]}
    m.update(over)
    m["manifest_sha256"] = manifest_hash(m)
    return m


def _record(session="2026-11-10", asset="WIN", scope="mini", side=1,
            valid=True):
    from types import SimpleNamespace
    x = [0.0] * SCOPE_SIZE[scope]
    x[0], x[3] = 1.0, side
    return SimpleNamespace(
        valid=valid, schema_version=FEATURE_SCHEMA_VERSION, asset=asset,
        session=session, side=side, record_id="fixture-record",
        mini_features=tuple(x) if scope == "mini" else None,
        paired_features=tuple(x) if scope == "paired" else None)


def _self_test():
    import unittest

    class T(unittest.TestCase):
        def test_ridge_exact_and_cuts(self):
            model = _load(_manifest(), allow_fixture=True)
            p = predict(model, _record())
            self.assertEqual((p.decision, p.predicted_net_brl),
                             ("ACCEPT", 2.0))  # intercept, coef 0
            self.assertTrue(p.pass_cut_0 and p.pass_cut_1tick)

        def test_ridge_scaler_math(self):
            m = _manifest()
            m["parameters"]["coefficients"][0] = 4.0
            m["parameters"]["scaler_mean"][0] = 0.5
            m["parameters"]["scaler_scale"][0] = 2.0
            m["manifest_sha256"] = manifest_hash(m)
            p = predict(_load(m, allow_fixture=True), _record())
            self.assertEqual(p.predicted_net_brl, 2.0 + 4.0 * 0.25)

        def test_rf_traversal_average(self):
            model = _load(_manifest("random_forest"), allow_fixture=True)
            p = predict(model, _record())  # x0=1 > 0.5 -> (3+1)/2
            self.assertEqual(p.predicted_net_brl, 2.0)

        def test_embargo_and_training_abstain(self):
            model = _load(_manifest(), allow_fixture=True)
            for session, reason in (("2026-11-06", "sessao_de_treino"),
                                    ("2026-11-09", "dentro_do_embargo")):
                p = predict(model, _record(session=session))
                self.assertEqual((p.decision, p.reasons),
                                 ("ABSTAIN", (reason,)))
                self.assertIsNone(p.predicted_net_brl)

        def test_incompatible_abstain(self):
            model = _load(_manifest(), allow_fixture=True)
            self.assertEqual(predict(model, _record(asset="WDO")).reasons,
                             ("asset_divergente",))
            self.assertEqual(predict(model, _record(valid=False)).decision,
                             "ABSTAIN")
            bad = _record()
            bad.mini_features = (float("nan"),) + bad.mini_features[1:]
            self.assertEqual(predict(model, bad).reasons,
                             ("vetor_incompativel",))
            bad2 = _record()
            bad2.side = -1
            self.assertEqual(predict(model, bad2).reasons,
                             ("lado_inconsistente",))

        def test_paired_scope(self):
            model = _load(_manifest(scope="paired"), allow_fixture=True)
            p = predict(model, _record(scope="paired"))
            self.assertEqual(p.decision, "ACCEPT")
            self.assertEqual(predict(model, _record()).decision, "ABSTAIN")

        def test_manifest_tamper_and_frozen_hyper(self):
            m = _manifest()
            pinned = manifest_hash(m)
            m["parameters"]["intercept"] = 99.0  # re-hash interno nao basta
            m["manifest_sha256"] = manifest_hash(m)
            with self.assertRaises(ValueError):
                load_manifest(m, pinned, calendar_hash(m["trading_calendar"]),
                          allow_fixture=True)
            with self.assertRaises(ValueError):
                _load(_manifest(hyperparameters={
                    **RIDGE_HYPERPARAMETERS, "alpha": 1.0}),
                    allow_fixture=True)
            with self.assertRaises(ValueError):
                _load(_manifest(embargo_sessions=0), allow_fixture=True)
            with self.assertRaises(ValueError):
                _load(_manifest(training_sessions=["2026-11-02"] * 5),
                      allow_fixture=True)

        def test_reordered_feature_names_rejected(self):
            m = _manifest()
            m["feature_names"] = list(reversed(m["feature_names"]))
            with self.assertRaises(ValueError):
                _load(m, allow_fixture=True)

        def test_parameters_deeply_immutable(self):
            model = _load(_manifest(), allow_fixture=True)
            with self.assertRaises(TypeError):
                model.manifest["parameters"]["intercept"] = -99.0
            with self.assertRaises(TypeError):
                model.manifest["parameters"]["coefficients"][0] = 9.0
            self.assertEqual(predict(model, _record()).decision, "ACCEPT")

        def test_embargo_counted_by_calendar(self):
            # Declarar 5 sessoes de embargo com elegivel apos 1 pregao.
            with self.assertRaises(ValueError):
                _load(_manifest(embargo_sessions=5), allow_fixture=True)
            model = _load(_manifest(), allow_fixture=True)
            self.assertEqual(predict(model, _record(
                session="2026-11-12")).reasons,
                ("sessao_fora_do_calendario",))

        def test_rf100_research_vs_fixture(self):
            fixture = _manifest("random_forest")  # 2 arvores
            with self.assertRaises(ValueError):
                _load(fixture)  # fixture sem autorizacao explicita
            research = _manifest(
                "random_forest", config_profile="research_frozen",
                calendar_id=ORIGINAL_CALENDAR_ID,
                trading_calendar=list(ORIGINAL_CALENDAR["WIN"]),
                calendar_sha256=calendar_hash(ORIGINAL_CALENDAR["WIN"]),
                training_sessions=list(ORIGINAL_CALENDAR["WIN"][:5]),
                embargo_until_session=ORIGINAL_CALENDAR["WIN"][6])
            with self.assertRaises(ValueError):
                _load(research)  # 2 != 100 congeladas
            research["hyperparameters"] = dict(RF_HYPERPARAMETERS)
            research["parameters"] = {"trees": [{"value": 2.0}]
                                      * RF_N_ESTIMATORS}
            model = _load(research)
            self.assertFalse(model.is_fixture)
            rec = _record(session=ORIGINAL_CALENDAR["WIN"][6])
            self.assertEqual(predict(model, rec).predicted_net_brl, 2.0)

        def test_calendar_external_reference_and_fixed_embargo(self):
            m = _manifest()
            with self.assertRaises(ValueError):  # pin externo errado
                load_manifest(m, manifest_hash(m), "0" * 64,
                              allow_fixture=True)
            with self.assertRaises(ValueError):  # embargo nao e variavel
                _load(_manifest(embargo_sessions=2,
                                embargo_until_session="2026-11-11"),
                      allow_fixture=True)
            with self.assertRaises(ValueError):  # research: calendario original
                _load(_manifest(config_profile="research_frozen"))

        def test_rf_float32_threshold_neighbors_overflow(self):
            thr = float32_value(0.1)  # 0.10000000149011612
            m = _manifest("random_forest")
            m["parameters"] = {"trees": [
                {"feature": 0, "threshold": thr,
                 "left": {"value": -1.0}, "right": {"value": 3.0}},
                {"value": 1.0}]}
            m["manifest_sha256"] = manifest_hash(m)
            model = _load(m, allow_fixture=True)
            def at(v):
                rec = _record(); rec.mini_features = (v,) + rec.mini_features[1:]
                return predict(model, rec)
            # vizinho f64 acima do threshold arredonda p/ o mesmo f32: esquerda
            self.assertEqual(at(math.nextafter(thr, 1.0)).predicted_net_brl, 0.0)
            self.assertEqual(at(thr).predicted_net_brl, 0.0)
            # meio-ulp f32 acima: proximo f32 > threshold: direita
            self.assertEqual(at(thr + 2**-28).predicted_net_brl, 2.0)
            self.assertEqual(at(math.nextafter(thr, -1.0)).predicted_net_brl, 0.0)
            for v in (1e39, -1e39, FLOAT32_MAX * 2):
                p = at(v)
                self.assertEqual((p.decision, p.reasons),
                                 ("ABSTAIN", ("feature_overflow_float32",)))
            self.assertEqual(at(1e-50).predicted_net_brl, 0.0)  # underflow -> 0

        def test_no_fit_surface(self):
            for name in ("fit", "train", "evaluate", "partial_fit"):
                self.assertFalse(hasattr(FrozenModel, name))
                self.assertNotIn(name, globals())

    suite = unittest.defaultTestLoader.loadTestsFromTestCase(T)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(_self_test())
