#!/usr/bin/env python3
"""QF-008 (WDO) -- preparacao da reproducao exata, SEM fit.

Chat 7734702099: preparar em branch isolada a reproducao exata do QF008
(profit_rf_confidence) com manifesto original, comparacao das metricas por
sessao, exportacao duravel e paridade de predict_proba; NAO executar novo
fit ate autorizacao especifica do Dejair. Em paralelo, mapear e testar a
integracao gestao/decisao/ledger paper com fixtures explicitamente
sinteticas (entrada/saida automaticas, bloqueios, registro de experiencia).

Este modulo nao treina nada: nao importa sklearn, nao chama fit e nao tem
superficie de ordem. O comando de reproducao (que executa o fit original)
fica apenas REGISTRADO no plano, bloqueado ate autorizacao especifica,
manifesto/lote originais recuperados e hashes conferidos na VM.

Cobertura real do manifesto original (profit_rf_multiday.CALENDAR):
- manifesto: 22 datas fixas (NOV 13 + DEC 9);
- WDO pareado (DOL+WDO) nas 22 datas = 44 arquivos;
- WIN pareado (IND+WIN) so nas 9 datas de dezembro = 18 arquivos;
- INDZ26 tambem exigido nas 13 datas de novembro = 13 arquivos;
- total 75 CSVs. Logo "22 datas" e o total do manifesto E o numero de
  datas WDO pareadas; WIN nao tem 22 datas.
- Avaliacoes walk-forward (treino expansivo, minimo 5 sessoes, sem treino
  no mesmo dia): WDO 17 sessoes avaliadas (2026-11-18..2026-12-11),
  WIN 4 (2026-12-08..2026-12-11). Cortes seletivos fixos 0.60/0.65/0.70/
  0.75 reportados todos; nenhum limiar selecionado retrospectivamente e
  nenhum aprovado -- mesmo reproduzido, o QF008 WDO praticamente so
  abstem (cortes >=0.65: zero aceitos no historico reportado).
"""
import argparse
import hashlib
import json
import math
import struct
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path
from zoneinfo import ZoneInfo

from profit_rf_confidence import CUTS
from profit_rf_multiday import CALENDAR, NOV, DEC, contracts

SP_TZ = ZoneInfo("America/Sao_Paulo")

# Blobs originais conferidos (SHA ae82409e, Chat 7734702099).
CODE_BLOBS = {
    "scripts/profit_rf_pilot.py":
        "ce45ff4024771919d525f15ccb06ac04a2690093",
    "scripts/profit_rf_multiday.py":
        "afd8721d35e6812520ec31f41419d406e1f4a350",
    "scripts/profit_rf_confidence.py":
        "05b11179849bfbc58647f47ab35745acdb915dc9",
}

ARMS = ("mini_original", "paired_original", "mini_extended",
        "paired_extended")

# Nomes na ordem exata de profit_rf_confidence.examples():
# x=base(mini)+[side] (4); y=x+base(full) (7); z=x+history(mini) (14);
# z+base(full)+history(full) (27). Identicos aos de qf016_feature_adapter.
_BASE = ("imbalance_aligned", "log_total", "large_lot_imbalance_aligned")
_HISTORY = ("hist_log_speed_current", "hist_present_1", "hist_imbalance_1",
            "hist_log_speed_1", "hist_speed_delta_1", "hist_present_2",
            "hist_imbalance_2", "hist_log_speed_2", "hist_speed_delta_2",
            "hist_persistence")
_MINI_BASE = tuple(f"mini_{n}" for n in _BASE)
_FULL_BASE = tuple(f"full_{n}" for n in _BASE)
_MINI_HIST = tuple(f"mini_{n}" for n in _HISTORY)
_FULL_HIST = tuple(f"full_{n}" for n in _HISTORY)
ARM_FEATURES = {
    "mini_original": _MINI_BASE + ("side",),
    "paired_original": _MINI_BASE + ("side",) + _FULL_BASE,
    "mini_extended": _MINI_BASE + ("side",) + _MINI_HIST,
    "paired_extended": _MINI_BASE + ("side",) + _MINI_HIST
                       + _FULL_BASE + _FULL_HIST,
}
assert [len(ARM_FEATURES[a]) for a in ARMS] == [4, 7, 14, 27]

# Hiperparametros originais de profit_rf_confidence.fit() -- nao alterar.
HYPERPARAMETERS = {
    "n_estimators": 100, "max_depth": 4, "min_samples_leaf": 30,
    "random_state": 42, "n_jobs": 2,
}

# Referencia historica AGREGADA WDO reportada na issue #3 (7734673996).
# O metodo de agregacao (media igual por dia vs pooled) NAO foi declarado
# naquele relatorio e as metricas diarias historicas nao foram localizadas;
# comparacao por sessao fica bloqueada ate recuperar o JSON historico.
# Tolerancias pre-registradas refletem o arredondamento reportado
# (accuracy em % com 2 casas; Brier com 7 casas).
HISTORICAL_WDO_AGGREGATE = {
    "provenance": "issue #3 comment 7734673996 (agregado reportado; "
                  "metodo de agregacao nao declarado; diario nao localizado)",
    "constant": {"accuracy": 0.5389, "brier": 0.2485896},
    "mini_original": {"accuracy": 0.5365, "brier": 0.2491891},
    "paired_original": {"accuracy": 0.5374, "brier": 0.2489841},
    "mini_extended": {"accuracy": 0.5393, "brier": 0.2487795},
    "paired_extended": {"accuracy": 0.5391, "brier": 0.2487311},
    "selective_wdo": {
        "0.6": {"mini_original": {"accepted": 1, "hits": 0},
                "paired_original": {"accepted": 0, "hits": 0},
                "mini_extended": {"accepted": 0, "hits": 0},
                "paired_extended": {"accepted": 0, "hits": 0}},
        "0.65": "zero aceitos em todos os bracos",
        "0.7": "zero aceitos em todos os bracos",
        "0.75": "zero aceitos em todos os bracos",
    },
}
AGGREGATE_TOLERANCES = {"accuracy": 1e-4, "brier": 1e-6}
SESSION_TOLERANCES = {"accuracy": 1e-9, "brier": 1e-9, "log_loss": 1e-9}
PARITY_TOLERANCE = 1e-12

EXPORT_SCHEMA = "qf008-rf-classifier-v1"


def coverage_report():
    """Cobertura exata derivada do CALENDAR original (sem ler dados)."""
    per_day = {}
    total_files = 0
    for day in NOV + DEC:
        expected = {"INDZ26"}
        for asset, dates in CALENDAR.items():
            if day in dates:
                expected.update(contracts(asset, day)[:2])
        per_day[day] = sorted(expected)
        total_files += len(expected)
    out = {"manifest_dates": len(NOV + DEC), "nov_dates": len(NOV),
           "dec_dates": len(DEC), "total_files": total_files,
           "files_per_day": per_day, "assets": {}}
    for asset, dates in CALENDAR.items():
        evals = [{"day": dates[i], "training_dates": list(dates[:i])}
                 for i in range(5, len(dates))]
        out["assets"][asset] = {
            "paired_dates": len(dates), "first_date": dates[0],
            "last_date": dates[-1],
            "paired_files": 2 * len(dates),
            "evaluation_sessions": len(evals),
            "first_evaluation": evals[0] if evals else None,
            "last_evaluation": evals[-1] if evals else None,
            "contracts_by_date": {d: list(contracts(asset, d)[:2])
                                  for d in dates},
        }
    return out


def validate_manifest(manifest, check_files=False, base_dir=None):
    """Espelha as checagens de profit_rf_confidence.run() SEM scan/fit.

    Fail-closed: retorna valid=False com todos os motivos; nunca corrige
    manifesto, nunca infere arquivo/hash ausente. check_files=True apenas
    confere existencia + SHA-256 dos CSVs (a contagem de linhas continua
    sendo verificada pelo scan original na reproducao autorizada).
    """
    errors = []
    if not isinstance(manifest, dict):
        return {"valid": False, "errors": ["manifesto_nao_objeto"]}
    synthetic = manifest.get("synthetic")
    if type(synthetic) is not bool:
        errors.append("synthetic_ausente_ou_nao_bool")
    elif not synthetic:
        if manifest.get("research_authorized") is not True:
            errors.append("research_authorized_ausente")
        if not str(manifest.get("rights_reference", "")).strip():
            errors.append("rights_reference_ausente")
        if manifest.get("timezone") != "America/Sao_Paulo":
            errors.append("timezone_divergente")
    days = manifest.get("days")
    if not isinstance(days, dict) or set(days) != set(NOV + DEC):
        errors.append("datas_divergentes_das_22_fixas")
        days = days if isinstance(days, dict) else {}
    seen = set()
    files = 0
    for day in NOV + DEC:
        entries = days.get(day)
        expected = {"INDZ26"}
        for asset, dates in CALENDAR.items():
            if day in dates:
                expected.update(contracts(asset, day)[:2])
        if not isinstance(entries, dict) or set(entries) != expected:
            errors.append(f"inventario_contratos_divergente:{day}")
            continue
        for symbol, entry in sorted(entries.items()):
            files += 1
            if not isinstance(entry, dict):
                errors.append(f"entrada_invalida:{day}:{symbol}")
                continue
            sha = entry.get("sha256")
            if not (isinstance(sha, str) and len(sha) == 64
                    and all(c in "0123456789abcdef" for c in sha)):
                errors.append(f"sha256_invalido:{day}:{symbol}")
            elif sha in seen:
                errors.append(f"sha256_duplicado:{day}:{symbol}")
            else:
                seen.add(sha)
            if type(entry.get("rows")) is not int or entry["rows"] <= 0:
                errors.append(f"rows_invalido:{day}:{symbol}")
            path = entry.get("path")
            if not isinstance(path, str) or not path.strip():
                errors.append(f"path_ausente:{day}:{symbol}")
            elif check_files:
                p = Path(path)
                if base_dir and not p.is_absolute():
                    p = Path(base_dir) / p
                if not p.is_file():
                    errors.append(f"arquivo_ausente:{day}:{symbol}")
                elif hashlib.sha256(p.read_bytes()).hexdigest() != sha:
                    errors.append(f"arquivo_hash_divergente:{day}:{symbol}")
    return {"valid": not errors, "errors": errors,
            "synthetic": synthetic, "files_declared": files,
            "coverage": coverage_report()}


def aggregate_daily(daily):
    """Media igual por dia (metodo declarado) a partir do daily original."""
    valid = [d for d in daily
             if d.get("evaluation", {}).get("status") == "trained"]
    if not valid:
        return None
    out = {"method": "equal_day_mean", "sessions": len(valid)}
    for arm in ("constant",) + ARMS:
        out[arm] = {m: sum(d["evaluation"][arm][m] for d in valid)
                    / len(valid)
                    for m in ("accuracy", "brier", "log_loss")}
        selective = {}
        for cut in CUTS:
            acc = sum(d["evaluation"][arm]["selective"][str(cut)]["accepted"]
                      for d in valid)
            hits = sum(d["evaluation"][arm]["selective"][str(cut)]["hits"]
                       for d in valid)
            selective[str(cut)] = {"accepted": acc, "hits": hits}
        out[arm]["selective_totals"] = selective
    return out


def compare_session_metrics(reproduced_daily, historical_daily,
                            tolerances=SESSION_TOLERANCES):
    """Compara metricas por sessao/braco; historico ausente = bloqueado."""
    if not historical_daily:
        return {"status": "blocked_missing_historical_daily",
                "reason": "metricas diarias historicas QF008 nao "
                          "localizadas; nao inventar referencia"}
    hist = {d["day"]: d for d in historical_daily}
    diffs = []
    compared = 0
    for day_row in reproduced_daily:
        day = day_row["day"]
        if day not in hist:
            diffs.append({"day": day, "diff": "sessao_sem_referencia"})
            continue
        ev, hv = day_row["evaluation"], hist[day]["evaluation"]
        if ev.get("status") != hv.get("status"):
            diffs.append({"day": day, "diff": "status_divergente",
                          "reproduced": ev.get("status"),
                          "historical": hv.get("status")})
            continue
        if ev.get("status") != "trained":
            continue
        if day_row.get("training_dates") != hist[day].get("training_dates"):
            diffs.append({"day": day, "diff": "training_dates_divergentes"})
        for arm in ("constant",) + ARMS:
            for metric, tol in tolerances.items():
                compared += 1
                delta = ev[arm][metric] - hv[arm][metric]
                if not math.isfinite(delta) or abs(delta) > tol:
                    diffs.append({"day": day, "arm": arm, "metric": metric,
                                  "reproduced": ev[arm][metric],
                                  "historical": hv[arm][metric],
                                  "delta": delta})
            for cut in CUTS:
                r = ev[arm]["selective"][str(cut)]
                h = hv[arm]["selective"][str(cut)]
                compared += 1
                if (r["accepted"], r["hits"]) != (h["accepted"], h["hits"]):
                    diffs.append({"day": day, "arm": arm, "cut": str(cut),
                                  "reproduced": [r["accepted"], r["hits"]],
                                  "historical": [h["accepted"], h["hits"]]})
    return {"status": "match" if compared and not diffs else "divergent",
            "compared": compared, "diffs": diffs,
            "tolerances": tolerances}


def compare_aggregate(reproduced_aggregate,
                      historical=HISTORICAL_WDO_AGGREGATE,
                      tolerances=AGGREGATE_TOLERANCES):
    """Compara agregado reproduzido com a referencia reportada.

    So e conclusivo se o metodo de agregacao historico for o mesmo do
    reproduzido (declarado em reproduced_aggregate['method']); caso
    contrario o resultado e diagnostico, nao aprovacao.
    """
    if not reproduced_aggregate:
        return {"status": "blocked_no_reproduced_aggregate"}
    diffs = []
    for arm in ("constant",) + ARMS:
        for metric, tol in tolerances.items():
            delta = reproduced_aggregate[arm][metric] - historical[arm][metric]
            if abs(delta) > tol:
                diffs.append({"arm": arm, "metric": metric,
                              "reproduced": reproduced_aggregate[arm][metric],
                              "historical": historical[arm][metric],
                              "delta": delta})
    return {"status": "match" if not diffs else "divergent",
            "method_reproduced": reproduced_aggregate.get("method"),
            "method_historical": "nao_declarado",
            "conclusive": False, "diffs": diffs, "tolerances": tolerances,
            "provenance": historical["provenance"]}


# --- exportacao duravel do classificador (schema proprio, nao QF016B) ---

def _canonical_sha256(obj):
    blob = json.dumps(obj, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=True).encode()
    return hashlib.sha256(blob).hexdigest()


def export_forest(estimator, *, asset, arm, training_dates,
                  data_manifest_sha256, sklearn_version,
                  config_profile="research"):
    """Exporta um RandomForestClassifier JA treinado (nunca treina aqui).

    Le apenas atributos do estimador (classes_, estimators_[].tree_,
    get_params()). Perfil research exige hiperparametros originais exatos
    e 100 arvores; fixture e rotulado e nao pode ser promovido.
    """
    if arm not in ARM_FEATURES:
        raise ValueError("braco_desconhecido")
    if asset not in CALENDAR:
        raise ValueError("asset_desconhecido")
    if config_profile not in ("research", "fixture"):
        raise ValueError("config_profile_invalido")
    classes = [int(c) for c in estimator.classes_]
    if classes != [0, 1]:
        raise ValueError("classes_divergentes_de_0_1")
    params = dict(estimator.get_params())
    if config_profile == "research":
        for key, expected in HYPERPARAMETERS.items():
            if params.get(key) != expected:
                raise ValueError(f"hiperparametro_divergente:{key}")
        if len(estimator.estimators_) != HYPERPARAMETERS["n_estimators"]:
            raise ValueError("n_arvores_divergente")
    if int(estimator.n_features_in_) != len(ARM_FEATURES[arm]):
        raise ValueError("n_features_divergente_do_braco")
    trees = []
    for est in estimator.estimators_:
        tree = est.tree_
        nodes = []
        for i in range(tree.node_count):
            left, right = int(tree.children_left[i]), int(tree.children_right[i])
            counts = [float(tree.value[i][0][0]), float(tree.value[i][0][1])]
            if left == -1 and right == -1:
                nodes.append({"leaf_counts": counts})
            else:
                nodes.append({"feature": int(tree.feature[i]),
                              "threshold": float(tree.threshold[i]),
                              "left": left, "right": right,
                              "counts": counts})
        trees.append({"nodes": nodes})
    manifest = {
        "schema": EXPORT_SCHEMA, "config_profile": config_profile,
        "asset": asset, "arm": arm,
        "feature_names": list(ARM_FEATURES[arm]),
        "classes": classes, "hyperparameters": params,
        "training_dates": list(training_dates),
        "data_manifest_sha256": data_manifest_sha256,
        "code_blobs": CODE_BLOBS, "sklearn_version": sklearn_version,
        "cuts_reported": [str(c) for c in CUTS],
        "cut_selected": None, "probability_calibrated": False,
        "promotion_approved": False, "order_permission": False,
        "trees": trees,
    }
    manifest["manifest_sha256"] = _canonical_sha256(
        {k: v for k, v in manifest.items() if k != "manifest_sha256"})
    return manifest


def load_classifier_manifest(manifest, expected_sha256,
                             allow_fixture=False):
    """Valida manifesto exportado com pin EXTERNO; fail-closed."""
    if not isinstance(manifest, dict) or manifest.get("schema") != EXPORT_SCHEMA:
        raise ValueError("schema_invalido")
    if manifest.get("config_profile") == "fixture" and not allow_fixture:
        raise ValueError("fixture_nao_autorizada")
    if manifest.get("config_profile") not in ("research", "fixture"):
        raise ValueError("config_profile_invalido")
    body = {k: v for k, v in manifest.items() if k != "manifest_sha256"}
    if _canonical_sha256(body) != manifest.get("manifest_sha256"):
        raise ValueError("manifest_sha256_autocontido_divergente")
    if expected_sha256 != manifest["manifest_sha256"]:
        raise ValueError("pin_externo_divergente")
    arm = manifest.get("arm")
    if arm not in ARM_FEATURES or \
            manifest.get("feature_names") != list(ARM_FEATURES[arm]):
        raise ValueError("feature_names_divergentes_do_braco")
    if manifest.get("classes") != [0, 1]:
        raise ValueError("classes_invalidas")
    if manifest.get("cut_selected") is not None or \
            manifest.get("promotion_approved") is not False or \
            manifest.get("order_permission") is not False:
        raise ValueError("manifesto_promovido_sem_autorizacao")
    trees = manifest.get("trees")
    if not isinstance(trees, list) or not trees:
        raise ValueError("arvores_ausentes")
    if manifest["config_profile"] == "research" and \
            len(trees) != HYPERPARAMETERS["n_estimators"]:
        raise ValueError("n_arvores_divergente")
    n_feat = len(ARM_FEATURES[arm])
    for tree in trees:
        nodes = tree.get("nodes") if isinstance(tree, dict) else None
        if not isinstance(nodes, list) or not nodes:
            raise ValueError("arvore_invalida")
        for node in nodes:
            counts = node.get("leaf_counts", node.get("counts"))
            if not (isinstance(counts, list) and len(counts) == 2
                    and all(isinstance(c, (int, float))
                            and math.isfinite(c) and c >= 0 for c in counts)
                    and sum(counts) > 0):
                raise ValueError("contagens_invalidas")
            if "leaf_counts" not in node:
                if not (type(node.get("feature")) is int
                        and 0 <= node["feature"] < n_feat
                        and isinstance(node.get("threshold"), (int, float))
                        and math.isfinite(node["threshold"])
                        and type(node.get("left")) is int
                        and type(node.get("right")) is int
                        and 0 <= node["left"] < len(nodes)
                        and 0 <= node["right"] < len(nodes)):
                    raise ValueError("no_interno_invalido")
    return manifest


def _float32(value):
    return struct.unpack("f", struct.pack("f", float(value)))[0]


def predict_proba(manifest, vector):
    """predict_proba do manifesto: media das probas das arvores.

    Replica a semantica sklearn: feature convertida a float32 antes da
    comparacao com threshold float64; folha normaliza contagens de classe;
    floresta = media simples das arvores. Probabilidade NAO calibrada.
    """
    names = manifest["feature_names"]
    if len(vector) != len(names):
        raise ValueError("vetor_tamanho_divergente")
    x = []
    for v in vector:
        if isinstance(v, bool) or not isinstance(v, (int, float)) \
                or not math.isfinite(v):
            raise ValueError("feature_nao_finita")
        x.append(_float32(v))
    p1_total = 0.0
    for tree in manifest["trees"]:
        nodes = tree["nodes"]
        i = 0
        while "leaf_counts" not in nodes[i]:
            node = nodes[i]
            i = node["left"] if x[node["feature"]] <= node["threshold"] \
                else node["right"]
        c0, c1 = nodes[i]["leaf_counts"]
        p1_total += c1 / (c0 + c1)
    p1 = p1_total / len(manifest["trees"])
    return [1.0 - p1, p1]


def parity_check(manifest, vectors, expected_probas,
                 tolerance=PARITY_TOLERANCE):
    """Paridade predict_proba manifesto vs referencia; expected obrigatorio."""
    if not vectors or len(vectors) != len(expected_probas):
        raise ValueError("expected_ausente_ou_desalinhado")
    diffs = []
    for idx, (vector, expected) in enumerate(zip(vectors, expected_probas)):
        if not (isinstance(expected, (list, tuple)) and len(expected) == 2
                and all(math.isfinite(p) and 0 <= p <= 1 for p in expected)):
            raise ValueError("expected_invalido")
        got = predict_proba(manifest, vector)
        for cls in (0, 1):
            if abs(got[cls] - expected[cls]) > tolerance:
                diffs.append({"index": idx, "class": cls, "got": got[cls],
                              "expected": expected[cls]})
    return {"match": not diffs, "compared": len(vectors),
            "tolerance": tolerance, "diffs": diffs}


# --- decisao + integracao gestao/ledger (fixtures sinteticas) ---

def decide(probability, side, cut):
    """Aceita so a direcao original se p>=corte pre-registrado; senao abstem.

    Nenhum corte esta aprovado: cut=None (padrao de producao) abstem sempre.
    """
    if side not in (1, -1):
        raise ValueError("lado_invalido")
    if not (isinstance(probability, (int, float))
            and math.isfinite(probability) and 0 <= probability <= 1):
        raise ValueError("probabilidade_invalida")
    if cut is None:
        return {"decision": "ABSTAIN", "reason": "nenhum_corte_aprovado",
                "side": side, "probability": probability, "cut": None}
    if cut not in CUTS:
        raise ValueError("corte_fora_dos_pre_registrados")
    if probability >= cut:
        return {"decision": "ACCEPT", "reason": "p_acima_do_corte",
                "side": side, "probability": probability, "cut": cut}
    return {"decision": "ABSTAIN", "reason": "p_abaixo_do_corte",
            "side": side, "probability": probability, "cut": cut}


class ExperienceLedger:
    """Registro de experiencia paper com cadeia de hashes (sem ordens)."""

    def __init__(self):
        self.records = []

    def append(self, record):
        entry = dict(record)
        entry["prev_hash"] = self.records[-1]["record_hash"] \
            if self.records else "0" * 64
        entry["record_hash"] = _canonical_sha256(entry)
        self.records.append(entry)
        return entry

    def verify_chain(self):
        prev = "0" * 64
        for entry in self.records:
            body = {k: v for k, v in entry.items() if k != "record_hash"}
            if entry["prev_hash"] != prev or \
                    _canonical_sha256(body) != entry["record_hash"]:
                return False
            prev = entry["record_hash"]
        return True


def simulate_exit(side, entry_fill_ticks, stop_ticks, target_ticks,
                  max_hold_ticks, observed_ticks):
    """Saida automatica fixture: stop/alvo/tempo, preco observado adverso.

    Parametros de gestao NAO sao do QF008 original (que nao tem stop/alvo);
    sao fixture pre-registrada para testar integracao, nao estrategia.
    """
    for step, price in enumerate(observed_ticks, start=1):
        if side == 1 and price <= stop_ticks:
            return {"exit_ticks": price, "reason": "stop", "steps": step}
        if side == -1 and price >= stop_ticks:
            return {"exit_ticks": price, "reason": "stop", "steps": step}
        if side == 1 and price >= target_ticks:
            return {"exit_ticks": price, "reason": "target", "steps": step}
        if side == -1 and price <= target_ticks:
            return {"exit_ticks": price, "reason": "target", "steps": step}
        if step >= max_hold_ticks:
            return {"exit_ticks": price, "reason": "time", "steps": step}
    return None


def fixture_classifier_manifest():
    """Manifesto fixture com arvores construidas a mao (sem fit)."""
    def tree(threshold, left_counts, right_counts):
        return {"nodes": [
            {"feature": 0, "threshold": threshold, "left": 1, "right": 2,
             "counts": [left_counts[0] + right_counts[0],
                        left_counts[1] + right_counts[1]]},
            {"leaf_counts": left_counts},
            {"leaf_counts": right_counts}]}
    manifest = {
        "schema": EXPORT_SCHEMA, "config_profile": "fixture",
        "asset": "WDO", "arm": "mini_original",
        "feature_names": list(ARM_FEATURES["mini_original"]),
        "classes": [0, 1], "hyperparameters": dict(HYPERPARAMETERS),
        "training_dates": [], "data_manifest_sha256": "0" * 64,
        "code_blobs": CODE_BLOBS, "sklearn_version": "fixture-sem-sklearn",
        "cuts_reported": [str(c) for c in CUTS], "cut_selected": None,
        "probability_calibrated": False, "promotion_approved": False,
        "order_permission": False,
        "trees": [tree(0.2, [30.0, 10.0], [10.0, 30.0]),
                  tree(0.3, [20.0, 20.0], [5.0, 35.0]),
                  tree(0.1, [35.0, 5.0], [15.0, 25.0])],
    }
    manifest["manifest_sha256"] = _canonical_sha256(manifest)
    return manifest


def run_fixture_integration():
    """Ponta a ponta sintetico: proba -> decisao -> gate -> saida -> ledger."""
    from qf_paper_gate import PaperGate, TradePlan

    manifest = fixture_classifier_manifest()
    loaded = load_classifier_manifest(
        manifest, manifest["manifest_sha256"], allow_fixture=True)
    # vetor fixture: imbalance 0.25 -> arvores: direita(.75), esquerda(.5),
    # direita(.625) => p1=(0.75+0.5+0.625)/3=0.625
    vector = [0.25, 5.0, 0.1, 1]
    proba = predict_proba(loaded, vector)
    ledger = ExperienceLedger()
    now = datetime(2026, 12, 15, 9, 20, tzinfo=SP_TZ)
    decision = decide(proba[1], side=1, cut=0.60)  # corte fixture rotulado
    feature_hash = _canonical_sha256(
        {"feature_names": loaded["feature_names"], "vector": vector})
    base_record = {
        "fixture": True, "asset": "WDO", "contract": "WDOF27",
        "model_manifest_sha256": manifest["manifest_sha256"],
        "feature_hash": feature_hash, "probability": proba[1],
        "decision": decision["decision"], "cut": decision["cut"],
        "order_permission": False,
    }
    if decision["decision"] != "ACCEPT":
        ledger.append({**base_record, "gate": "nao_chamado_abstencao"})
        return {"proba": proba, "decision": decision,
                "ledger": ledger.records, "chain_ok": ledger.verify_chain()}
    # Gestao fixture (nao original, nao aprovada): stop 10t, alvo 20t,
    # hold 5 passos, custo WDO R$2.40 ida/volta, slippage 1 tick/perna.
    entry_ref, stop, target = 11282, 11272, 11302
    plan = TradePlan(
        asset="WDO", contract="WDOF27", side=1, quantity=1,
        entry_ref_ticks=entry_ref, stop_ticks=stop, target_ticks=target,
        max_hold_minutes=5, created_at=now,
        valid_until=now + timedelta(minutes=5), session="2026-12-15",
        config_version="qf008-fixture-v1", cost_brl=Decimal("2.40"),
        slippage_ticks=1, data_hash=feature_hash,
        data_timestamp=now - timedelta(seconds=1),
        decision_id="qf008-fixture-1", idempotency_key="qf008-fixture-1")
    gate = PaperGate(clock=lambda: now)
    verdict, auth = gate.evaluate(plan, plan.data_timestamp)
    record = {**base_record, "gate_status": verdict.status,
              "gate_reasons": list(verdict.reasons),
              "plan_fingerprint": plan.fingerprint()}
    if verdict.status != "PASS":
        ledger.append({**record, "exit": None, "pnl_brl": None})
        return {"proba": proba, "decision": decision, "verdict": verdict.status,
                "ledger": ledger.records, "chain_ok": ledger.verify_chain()}
    ok, reason = gate.consume(auth, plan, plan.data_timestamp)
    if not ok:
        ledger.append({**record, "consume": reason, "exit": None,
                       "pnl_brl": None})
        return {"proba": proba, "decision": decision, "verdict": verdict.status,
                "consume": reason, "ledger": ledger.records,
                "chain_ok": ledger.verify_chain()}
    entry_fill = entry_ref + plan.slippage_ticks
    exit_info = simulate_exit(1, entry_fill, stop, target, 5,
                              [11285, 11295, 11302])
    exit_fill = exit_info["exit_ticks"] - plan.slippage_ticks
    pnl = (Decimal(exit_fill - entry_fill) * Decimal("5")
           - plan.cost_brl) * plan.quantity
    closed, close_reason = gate.close_position(
        plan.idempotency_key, pnl, fill_ticks=exit_fill,
        quantity=1, side=-1)
    ledger.append({**record, "entry_fill_ticks": entry_fill,
                   "exit": exit_info, "exit_fill_ticks": exit_fill,
                   "pnl_brl": str(pnl), "closed": closed,
                   "close_reason": close_reason})
    return {"proba": proba, "decision": decision, "verdict": verdict.status,
            "entry_fill_ticks": entry_fill, "exit": exit_info,
            "exit_fill_ticks": exit_fill, "pnl_brl": str(pnl),
            "ledger": ledger.records, "chain_ok": ledger.verify_chain()}


def reproduction_plan():
    """Plano executavel registrado; execucao bloqueada ate autorizacao."""
    cov = coverage_report()
    return {
        "status": "prepared_not_executed",
        "authorization": "pendente: autorizacao especifica do Dejair "
                         "para o fit de reproducao (Chat 7734702099)",
        "coverage": {k: cov[k] for k in
                     ("manifest_dates", "nov_dates", "dec_dates",
                      "total_files")},
        "wdo": cov["assets"]["WDO"], "win": cov["assets"]["WIN"],
        "code_blobs": CODE_BLOBS,
        "environment_to_confirm_on_vm": {
            "python": "3.13.17 (reportado; confirmar na VM)",
            "scikit_learn": "1.8.0 (pin do CI original; confirmar na VM)",
            "local_prep_environment": "sem sklearn; nenhum fit local",
        },
        "pre_registered": {
            "walk_forward": "expansivo original: treino so com datas "
                            "anteriores, minimo 5 sessoes, sem mesmo dia",
            "arms": list(ARMS), "cuts_reported_all": [str(c) for c in CUTS],
            "cut_selected": None, "arm_selected_for_trading": None,
            "session_tolerances": SESSION_TOLERANCES,
            "aggregate_tolerances": AGGREGATE_TOLERANCES,
            "parity_tolerance": PARITY_TOLERANCE,
            "exportable_model_training_cut": "todos os 22 dias WDO ate "
                "2026-12-11, somente apos reproducao walk-forward "
                "conferida e autorizacao separada; validacao temporal "
                "apenas em pregoes posteriores ao corte",
        },
        "commands_after_authorization": [
            "cd scripts && python3 qf008_reproduction_prep.py "
            "--validate-manifest <manifesto.json> --check-files",
            "cd scripts && python3 profit_rf_confidence.py "
            "<manifesto.json> > qf008-reproduction.json",
            "# comparar daily vs historico (compare_session_metrics) e "
            "agregado (compare_aggregate); exportar os 4 bracos com "
            "export_forest + pin externo; paridade predict_proba vs "
            "sklearn nos vetores de avaliacao",
        ],
        "blockers": [
            "autorizacao especifica do fit pendente",
            "manifesto_QF007.json nao encontrado na VM e pasta canonica "
            "de CSVs ausente (Galego 7734858050): recuperar lote "
            "original + manifesto/pins, sem substituir dados",
            "metricas diarias historicas QF008 nao localizadas: "
            "comparacao por sessao bloqueada ate recuperar o JSON",
            "metodo de agregacao do historico reportado nao declarado",
            "nenhum corte/braco aprovado; gestao stop/alvo nao existe no "
            "original -- fixture nao e estrategia",
            "MT5 sem agressor Buyer/Seller validado nem sincronizacao "
            "cheio/mini: inferencia live permanece ABSTAIN",
        ],
        "export_schema": EXPORT_SCHEMA,
        "order_permission": False, "promotion_approved": False,
    }


def self_test():
    n = 0

    def check(cond, label):
        nonlocal n
        assert cond, label
        n += 1

    cov = coverage_report()
    check(cov["manifest_dates"] == 22 and cov["total_files"] == 75,
          "cobertura 22 datas/75 arquivos")
    check(cov["assets"]["WDO"]["paired_dates"] == 22
          and cov["assets"]["WDO"]["paired_files"] == 44
          and cov["assets"]["WDO"]["evaluation_sessions"] == 17
          and cov["assets"]["WDO"]["first_evaluation"]["day"]
          == "2026-11-18", "WDO 22 pareadas/17 avaliacoes")
    check(cov["assets"]["WIN"]["paired_dates"] == 9
          and cov["assets"]["WIN"]["evaluation_sessions"] == 4,
          "WIN 9 pareadas/4 avaliacoes")

    # manifesto sintetico estruturalmente valido (sem arquivos)
    days = {}
    for day in NOV + DEC:
        expected = {"INDZ26"}
        for asset, dates in CALENDAR.items():
            if day in dates:
                expected.update(contracts(asset, day)[:2])
        days[day] = {s: {"path": f"{day}-{s}.csv", "rows": 100,
                         "sha256": hashlib.sha256(
                             f"{day}{s}".encode()).hexdigest()}
                     for s in sorted(expected)}
    manifest = {"synthetic": True, "days": days}
    rep = validate_manifest(manifest)
    check(rep["valid"] and rep["files_declared"] == 75, "manifesto valido")
    bad = json.loads(json.dumps(manifest))
    bad["days"]["2026-11-11"].pop("WDOZ26")
    check(not validate_manifest(bad)["valid"], "manifesto incompleto rejeita")
    dup = json.loads(json.dumps(manifest))
    dup["days"]["2026-11-12"]["WDOZ26"]["sha256"] = \
        dup["days"]["2026-11-11"]["WDOZ26"]["sha256"]
    check(not validate_manifest(dup)["valid"], "hash duplicado rejeita")
    real = {"synthetic": False, "days": days}
    check(not validate_manifest(real)["valid"],
          "real sem autorizacao/direitos rejeita")

    # comparacao de metricas: bloqueada sem historico diario
    check(compare_session_metrics([], None)["status"]
          == "blocked_missing_historical_daily", "sem historico bloqueia")
    daily = [{"day": "2026-11-18", "training_dates": list(NOV[:5]),
              "evaluation": {"status": "trained"}}]
    for arm in ("constant",) + ARMS:
        daily[0]["evaluation"][arm] = {
            "accuracy": 0.5, "brier": 0.25, "log_loss": 0.69,
            "selective": {str(c): {"accepted": 0, "hits": 0,
                                   "eligible": 10, "coverage": 0.0,
                                   "hit_rate": None} for c in CUTS}}
    check(compare_session_metrics(daily, daily)["status"] == "match",
          "metricas iguais casam")
    agg = aggregate_daily(daily)
    check(agg["method"] == "equal_day_mean" and agg["sessions"] == 1,
          "agregado metodo declarado")
    check(compare_aggregate(agg)["conclusive"] is False,
          "agregado nao conclusivo sem metodo historico")

    # exportacao/paridade sem fit: stub de estimador ja treinado
    class StubTree:
        node_count = 3
        children_left = [-1, -1, -1]
        children_right = [-1, -1, -1]
        feature = [-2, -2, -2]
        threshold = [-2.0, -2.0, -2.0]
        value = [[[30.0, 10.0]], [[30.0, 10.0]], [[30.0, 10.0]]]

    class StubForest:
        classes_ = [0, 1]
        n_features_in_ = 4
        estimators_ = [type("E", (), {"tree_": StubTree()})()
                       for _ in range(100)]

        def get_params(self):
            return dict(HYPERPARAMETERS)

    exported = export_forest(
        StubForest(), asset="WDO", arm="mini_original",
        training_dates=list(NOV[:5]), data_manifest_sha256="a" * 64,
        sklearn_version="1.8.0")
    loaded = load_classifier_manifest(exported, exported["manifest_sha256"])
    check(predict_proba(loaded, [0.1, 1.0, 0.0, 1]) == [0.75, 0.25],
          "proba folha unica")
    check(parity_check(loaded, [[0.1, 1.0, 0.0, 1]], [[0.75, 0.25]])["match"],
          "paridade expected completo")
    try:
        load_classifier_manifest(exported, "b" * 64)
        check(False, "pin divergente deveria rejeitar")
    except ValueError:
        check(True, "pin divergente rejeita")

    # fixture: proba calculada a mao, decisao, gate, saida, ledger
    fx = fixture_classifier_manifest()
    fx_loaded = load_classifier_manifest(
        fx, fx["manifest_sha256"], allow_fixture=True)
    check(abs(predict_proba(fx_loaded, [0.25, 5.0, 0.1, 1])[1] - 0.625)
          < 1e-12, "proba fixture 0.625")
    check(decide(0.9, 1, None)["decision"] == "ABSTAIN",
          "sem corte aprovado abstem")
    check(decide(0.5, -1, 0.60)["decision"] == "ABSTAIN",
          "abaixo do corte abstem sem inverter")
    result = run_fixture_integration()
    check(result["verdict"] == "PASS" and result["exit"]["reason"]
          == "target" and result["pnl_brl"] == "87.60"
          and result["chain_ok"], "integracao fixture ponta a ponta")
    check(simulate_exit(1, 100, 90, 120, 3, [95, 89])["reason"] == "stop",
          "saida stop fixture")
    check(simulate_exit(-1, 100, 110, 80, 2, [101, 102])["reason"]
          == "time", "saida tempo fixture")

    plan = reproduction_plan()
    check(plan["status"] == "prepared_not_executed"
          and plan["order_permission"] is False, "plano bloqueado sem fit")
    print(f"qf008_reproduction_prep self-test: {n}/{n} OK "
          "(sem fit, sem sklearn, sem ordens)")
    return n


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--validate-manifest", type=Path)
    parser.add_argument("--check-files", action="store_true")
    parser.add_argument("--base-dir", type=Path)
    parser.add_argument("--plan", action="store_true")
    args = parser.parse_args()
    if args.validate_manifest:
        manifest = json.loads(
            args.validate_manifest.read_text(encoding="utf-8"))
        print(json.dumps(validate_manifest(
            manifest, check_files=args.check_files,
            base_dir=args.base_dir), indent=2, ensure_ascii=False))
    elif args.plan:
        print(json.dumps(reproduction_plan(), indent=2,
                         ensure_ascii=False))
    else:
        self_test()
