#!/usr/bin/env python3
"""QF-008 entrypoint de reproducao/exportacao/paridade + shadow.

Chat 7735018098 / 7735615178: o profit_rf_confidence.py original retorna
metricas e descarta os estimadores. Este entrypoint reutiliza scan() e
examples() originais e os hiperparametros originais, executa o walk-forward
capturando os estimadores de cada avaliacao, faz fit final SEPARADO com
corte 2026-12-11, exporta os 4 bracos (schema qf008-rf-classifier-v1),
compara o diario reproduzido com o JSON diario historico recuperado e
testa paridade predict_proba exportado vs sklearn.

SEM fit real nesta entrega: --reproduce sem --authorize-real-fit apenas
reporta o bloqueio (nenhum scan, nenhum fit). Manifesto e diario
recuperados na VM (Galego 7735443595) sao verificados por pin externo:
  manifesto QF007  abc548ffc10d7e246784acf777ee24477cb52f42c6f7eed82c012a4f77ef6f46
  diario QF008     ce0948f497d2bd35bc739e563dbd1eaee5d22c1290fcbfdb1f32ed2e9e94129d
Nenhum braco/corte e selecionado; gate sem aprovacao; sem superficie de
ordem. Pipeline shadow instrumenta contadores por estagio e motivos de
bloqueio; order_check/order_send nunca sao chamados (contadores zero com
etapa marcada nao_executada, nao contagem de oportunidade).
"""
import argparse
import hashlib
import json
import math
import sys
import time
from pathlib import Path

from profit_rf_confidence import CUTS, examples, selective
from profit_rf_multiday import CALENDAR, contracts
from profit_rf_pilot import scan
from qf008_reproduction_prep import (
    ARMS, ARM_FEATURES, HYPERPARAMETERS, aggregate_daily,
    compare_aggregate, compare_session_metrics, decide, export_forest,
    load_classifier_manifest, parity_check, predict_proba,
    validate_manifest,
)

RECOVERED_MANIFEST_SHA256 = (
    "abc548ffc10d7e246784acf777ee24477cb52f42c6f7eed82c012a4f77ef6f46")
RECOVERED_DAILY_SHA256 = (
    "ce0948f497d2bd35bc739e563dbd1eaee5d22c1290fcbfdb1f32ed2e9e94129d")
FINAL_FIT_CUT = "2026-12-11"
ENTRYPOINT_VERSION = "qf008-reproduction-entrypoint-v1"


def load_pinned_json(path, expected_sha256):
    """Le JSON somente se o SHA-256 dos bytes bater com o pin externo."""
    raw = Path(path).read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    if digest != expected_sha256:
        raise ValueError(
            f"pin_externo_divergente:{path}:esperado={expected_sha256}"
            f":obtido={digest}")
    return json.loads(raw.decode("utf-8")), digest


def historical_daily(daily_json, asset):
    """Extrai daily do JSON historico (formato run() original ou direto)."""
    if isinstance(daily_json, dict):
        results = daily_json.get("results")
        if isinstance(results, dict) and asset in results:
            daily = results[asset].get("daily")
            if isinstance(daily, list):
                return daily
        if isinstance(daily_json.get("daily"), list):
            return daily_json["daily"]
    raise ValueError("json_diario_sem_daily_do_ativo")


def fit_capture(train, test):
    """Replica profit_rf_confidence.fit() capturando os estimadores.

    Mesmos hiperparametros, mesmas metricas, mesmo selective() original;
    unica diferenca: retorna tambem {arm: modelo} em vez de descartar.
    """
    from sklearn.ensemble import RandomForestClassifier
    from sklearn.metrics import accuracy_score, brier_score_loss, log_loss
    y = [r[-1] for r in train]
    z = [r[-1] for r in test]
    if min(len(y), len(z)) < 50 or len(set(y)) != 2:
        return ({"status": "insufficient", "train": len(y),
                 "test": len(z)}, {})
    def score(p):
        return {"accuracy": float(accuracy_score(
                    z, [int(v >= .5) for v in p])),
                "brier": float(brier_score_loss(z, p)),
                "log_loss": float(log_loss(z, p, labels=[0, 1])),
                "selective": selective(z, p)}
    result = {"status": "trained", "train": len(y), "test": len(z),
              "constant": score([sum(y) / len(y)] * len(z))}
    models = {}
    for i, name in enumerate(ARMS):
        model = RandomForestClassifier(**HYPERPARAMETERS)
        model.fit([r[i] for r in train], y)
        models[name] = model
        result[name] = score(model.predict_proba([r[i] for r in test])[:, 1])
    return result, models


def walk_forward(manifest, asset, scan_fn=scan, examples_fn=examples,
                 fit_fn=fit_capture):
    """Walk-forward expansivo original capturando estimadores por sessao."""
    if asset not in CALENDAR:
        raise ValueError("asset_desconhecido")
    dates = CALENDAR[asset]
    train, daily, audits = [], [], []
    rows_by_date, captured = {}, []
    last_eval_rows = []
    for i, day in enumerate(dates):
        full, mini, tick = contracts(asset, day)
        entries = manifest["days"][day]
        f, _, _ = scan_fn(entries[full], day, full, tick, 100)
        m, p, _ = scan_fn(entries[mini], day, mini, tick, 250)
        rows, cov = examples_fn(f, m, p)
        rows_by_date[day] = rows
        audits.append({"day": day, "coverage": cov})
        if i >= 5:
            evaluation, models = fit_fn(train, rows)
            daily.append({"day": day, "training_dates": list(dates[:i]),
                          "evaluation": evaluation})
            captured.append({"day": day,
                             "arms_captured": sorted(models),
                             "status": evaluation["status"]})
            last_eval_rows = rows
        train.extend(rows)
    return {"asset": asset, "daily": daily, "audits": audits,
            "rows_by_date": rows_by_date, "captured": captured,
            "last_eval_rows": last_eval_rows}


def final_fit(rows_by_date, asset, cut=FINAL_FIT_CUT):
    """Fit final separado: treina so com datas <= corte; captura 4 bracos."""
    from sklearn.ensemble import RandomForestClassifier
    dates = [d for d in CALENDAR[asset] if d <= cut]
    if not dates or dates[-1] != cut:
        raise ValueError("corte_final_fora_do_calendario")
    train = [row for d in dates for row in rows_by_date.get(d, [])]
    y = [r[-1] for r in train]
    if len(y) < 50 or len(set(y)) != 2:
        raise ValueError("amostra_final_insuficiente")
    models = {}
    for i, name in enumerate(ARMS):
        model = RandomForestClassifier(**HYPERPARAMETERS)
        model.fit([r[i] for r in train], y)
        models[name] = model
    return {"training_dates": dates, "train_rows": len(train),
            "models": models}


def export_final(models, *, asset, training_dates, data_manifest_sha256,
                 sklearn_version):
    """Exporta os 4 bracos com pin externo = manifest_sha256 de cada um."""
    exported = {}
    for arm in ARMS:
        manifest = export_forest(
            models[arm], asset=asset, arm=arm,
            training_dates=training_dates,
            data_manifest_sha256=data_manifest_sha256,
            sklearn_version=sklearn_version, config_profile="research")
        loaded = load_classifier_manifest(
            manifest, manifest["manifest_sha256"])
        exported[arm] = {"manifest": loaded,
                         "external_pin": manifest["manifest_sha256"]}
    return exported


def parity_exported_vs_sklearn(exported, models, rows, max_vectors=200):
    """Paridade predict_proba exportado vs sklearn nos vetores dados."""
    if not rows:
        raise ValueError("sem_vetores_para_paridade")
    sample = rows[:max_vectors]
    out = {}
    for i, arm in enumerate(ARMS):
        vectors = [r[i] for r in sample]
        expected = [[float(p0), float(p1)] for p0, p1 in
                    models[arm].predict_proba(vectors)]
        out[arm] = parity_check(exported[arm]["manifest"], vectors, expected)
    return out


def run_reproduction(manifest_path, daily_path, output_dir, *,
                     asset="WDO", authorize_real_fit=False,
                     expected_manifest_sha256=RECOVERED_MANIFEST_SHA256,
                     expected_daily_sha256=RECOVERED_DAILY_SHA256,
                     base_dir=None):
    """Reproducao completa; sem autorizacao explicita nao escaneia nem treina."""
    if not authorize_real_fit:
        return {"status": "blocked",
                "blockers": ["autorizacao_explicita_do_fit_real_ausente"],
                "data_blocker": None,
                "recovered_pins": {
                    "manifest_sha256": RECOVERED_MANIFEST_SHA256,
                    "daily_sha256": RECOVERED_DAILY_SHA256},
                "scan_executed": False, "fit_executed": False,
                "order_permission": False}
    manifest, manifest_sha = load_pinned_json(
        manifest_path, expected_manifest_sha256)
    daily_json, daily_sha = load_pinned_json(
        daily_path, expected_daily_sha256)
    validation = validate_manifest(manifest, check_files=True,
                                   base_dir=base_dir)
    if not validation["valid"]:
        raise ValueError(f"manifesto_invalido:{validation['errors']}")
    hist_daily = historical_daily(daily_json, asset)
    wf = walk_forward(manifest, asset)
    session_cmp = compare_session_metrics(wf["daily"], hist_daily)
    aggregate = aggregate_daily(wf["daily"])
    aggregate_cmp = compare_aggregate(aggregate)
    final = final_fit(wf["rows_by_date"], asset)
    import sklearn
    exported = export_final(
        final["models"], asset=asset,
        training_dates=final["training_dates"],
        data_manifest_sha256=manifest_sha,
        sklearn_version=sklearn.__version__)
    parity = parity_exported_vs_sklearn(
        exported, final["models"], wf["last_eval_rows"])
    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    files = {}
    for arm in ARMS:
        path = out_dir / f"qf008-{asset.lower()}-{arm}.json"
        path.write_text(json.dumps(exported[arm]["manifest"], indent=2),
                        encoding="utf-8")
        files[arm] = {"path": str(path),
                      "external_pin": exported[arm]["external_pin"]}
    report = {
        "status": "executed", "entrypoint": ENTRYPOINT_VERSION,
        "asset": asset, "manifest_sha256": manifest_sha,
        "daily_sha256": daily_sha,
        "evaluations": len(wf["daily"]), "captured": wf["captured"],
        "session_comparison": session_cmp,
        "aggregate": aggregate, "aggregate_comparison": aggregate_cmp,
        "final_fit": {"training_dates": final["training_dates"],
                      "train_rows": final["train_rows"],
                      "cut": FINAL_FIT_CUT},
        "exported": files, "parity": parity,
        "cut_selected": None, "promotion_approved": False,
        "order_permission": False,
    }
    (out_dir / "qf008-reproduction-report.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    return report


class ShadowPipeline:
    """Pipeline shadow instrumentado: contadores por estagio/motivo.

    Nao tem superficie de ordem: order_check/order_send sao contadores
    sempre zero com etapa 'nao_executada'. Decisao QF008 sem corte
    aprovado abstem; feature ausente abstem antes da inferencia.
    """

    def __init__(self, asset="WDO", arm="paired_extended",
                 model_manifest=None, cut=None):
        if arm not in ARM_FEATURES:
            raise ValueError("braco_desconhecido")
        if cut is not None and cut not in CUTS:
            raise ValueError("corte_fora_dos_pre_registrados")
        self.asset, self.arm, self.cut = asset, arm, cut
        self.model_manifest = model_manifest
        self.counters = {
            "events_received": 0, "events_valid": 0,
            "windows_ready": 0, "candidates": 0,
            "feature_missing_by_name": {}, "inference_calls": 0,
            "votes": {"BUY": 0, "SELL": 0, "NEUTRAL": 0},
            "abstentions_by_reason": {},
            "window_abstentions_by_reason": {},
            "risk_plans_approved": 0, "risk_plans_blocked": 0,
            "order_check_attempts": 0, "order_send_attempts": 0,
            "fills": 0, "exits": 0, "open_positions": 0,
        }
        self.stages = {name: {"status": "nao_executada",
                              "last_heartbeat_monotonic": None}
                       for name in ("coletor", "ingestao", "validacao",
                                    "comparacao_profit", "features",
                                    "inferencia", "decisao", "risco",
                                    "execucao")}
        self.records = []

    def _beat(self, stage):
        self.stages[stage] = {"status": "executada",
                              "last_heartbeat_monotonic": time.monotonic()}

    def heartbeat(self, stage):
        """Heartbeat publico de estagio (coletor/validacao/etc.)."""
        if stage not in self.stages:
            raise ValueError("estagio_desconhecido")
        self._beat(stage)

    def record_abstention(self, reason, *, stage="validacao", side=None,
                          scope="window"):
        """Abstencao sem fabricar candidato (janela bloqueada a montante).

        scope='window' nao conta como candidato nem voto; scope=
        'candidate' conta na abstencao de candidato existente.
        """
        if stage not in self.stages:
            raise ValueError("estagio_desconhecido")
        if scope not in ("window", "candidate"):
            raise ValueError("escopo_abstencao_desconhecido")
        self._beat(stage)
        key = ("window_abstentions_by_reason" if scope == "window"
               else "abstentions_by_reason")
        self.counters[key][reason] = self.counters[key].get(reason, 0) + 1
        record = {"decision": "ABSTAIN", "reason": reason, "side": side,
                  "probability": None, "asset": self.asset,
                  "arm": self.arm, "scope": scope, "stage": stage,
                  "order_permission": False}
        self.records.append(record)
        return record

    def _abstain(self, reason, side=None, probability=None):
        self.counters["abstentions_by_reason"][reason] = \
            self.counters["abstentions_by_reason"].get(reason, 0) + 1
        self.counters["votes"]["NEUTRAL"] += 1
        record = {"decision": "ABSTAIN", "reason": reason, "side": side,
                  "probability": probability, "asset": self.asset,
                  "arm": self.arm, "order_permission": False}
        self.records.append(record)
        return record

    def process_candidate(self, features_by_name, side):
        """features_by_name: dict nome->valor ou None se ausente."""
        self._beat("ingestao")
        self.counters["events_received"] += 1
        self.counters["candidates"] += 1
        names = ARM_FEATURES[self.arm]
        missing = [n for n in names
                   if features_by_name.get(n) is None
                   or (isinstance(features_by_name.get(n), float)
                       and not math.isfinite(features_by_name[n]))]
        self._beat("features")
        if missing:
            for name in missing:
                self.counters["feature_missing_by_name"][name] = \
                    self.counters["feature_missing_by_name"].get(name, 0) + 1
            return self._abstain("feature_ausente:" + ",".join(missing),
                                 side=side)
        self.counters["events_valid"] += 1
        self.counters["windows_ready"] += 1
        if self.model_manifest is None:
            return self._abstain("modelo_ausente_sem_pin", side=side)
        vector = [features_by_name[n] for n in names]
        self._beat("inferencia")
        self.counters["inference_calls"] += 1
        probability = predict_proba(self.model_manifest, vector)[1]
        self._beat("decisao")
        decision = decide(probability, side, self.cut)
        if decision["decision"] != "ACCEPT":
            return self._abstain(decision["reason"], side=side,
                                 probability=probability)
        self.counters["votes"]["BUY" if side == 1 else "SELL"] += 1
        self._beat("risco")
        # Sem gestao aprovada no QF008: plano bloqueado, nunca executa.
        self.counters["risk_plans_blocked"] += 1
        record = {"decision": "ACCEPT_SHADOW", "reason": decision["reason"],
                  "side": side, "probability": probability,
                  "asset": self.asset, "arm": self.arm,
                  "risk": "bloqueado_sem_gestao_aprovada",
                  "order_permission": False}
        self.records.append(record)
        return record

    def report(self):
        return {"asset": self.asset, "arm": self.arm, "cut": self.cut,
                "counters": self.counters, "stages": self.stages,
                "records": self.records, "order_permission": False}


def fixture_parity():
    """Paridade real sklearn em fixture sintetica isolada (sem mercado)."""
    import sklearn
    from sklearn.ensemble import RandomForestClassifier
    rows = []
    for i in range(240):
        base = [math.sin(i * 0.7), math.log1p(100 + i),
                math.cos(i * 0.3), 1 if i % 2 else -1]
        label = int(base[0] + 0.2 * base[3] > 0)
        rows.append((base, base + [0.1, 4.0, -0.05],
                     base + [0.01 * j for j in range(10)],
                     base + [0.01 * j for j in range(23)], label))
    # dims: 4/7/14/27
    assert [len(rows[0][i]) for i in range(4)] == [4, 7, 14, 27]
    models = {}
    for i, arm in enumerate(ARMS):
        model = RandomForestClassifier(**HYPERPARAMETERS)
        model.fit([r[i] for r in rows], [r[-1] for r in rows])
        models[arm] = model
    exported = export_final(
        models, asset="WDO", training_dates=["fixture-sintetica"],
        data_manifest_sha256="0" * 64,
        sklearn_version=sklearn.__version__)
    parity = parity_exported_vs_sklearn(exported, models, rows,
                                        max_vectors=50)
    return {"fixture": True, "synthetic": True,
            "sklearn_version": sklearn.__version__,
            "parity": parity,
            "all_match": all(v["match"] for v in parity.values()),
            "order_permission": False}


def shadow_fixture():
    """Shadow com fixture: feature ausente, sem modelo, sem corte."""
    from qf008_reproduction_prep import fixture_classifier_manifest
    names = ARM_FEATURES["mini_original"]
    full = {n: v for n, v in zip(names, [0.25, 5.0, 0.1, 1])}
    pipe = ShadowPipeline(arm="mini_original", model_manifest=None)
    pipe.process_candidate({**full, names[0]: None}, side=1)
    pipe.process_candidate(full, side=1)
    manifest = fixture_classifier_manifest()
    loaded = load_classifier_manifest(
        manifest, manifest["manifest_sha256"], allow_fixture=True)
    pipe2 = ShadowPipeline(arm="mini_original", model_manifest=loaded,
                           cut=None)
    pipe2.process_candidate(full, side=1)
    return {"sem_modelo": pipe.report(), "com_fixture_sem_corte":
            pipe2.report()}


def self_test():
    n = 0
    def check(cond, label):
        nonlocal n
        assert cond, label
        n += 1
    blocked = run_reproduction("inexistente.json", "inexistente2.json",
                               "/tmp/qf008-nao-criar")
    check(blocked["status"] == "blocked"
          and blocked["fit_executed"] is False
          and blocked["scan_executed"] is False, "sem autorizacao bloqueia")
    check(blocked["recovered_pins"]["manifest_sha256"]
          == RECOVERED_MANIFEST_SHA256, "pin manifesto recuperado")
    daily = historical_daily(
        {"results": {"WDO": {"daily": [{"day": "2026-11-18"}]}}}, "WDO")
    check(daily[0]["day"] == "2026-11-18", "daily historico extraido")
    try:
        load_pinned_json(__file__, "0" * 64)
        check(False, "pin divergente deveria rejeitar")
    except ValueError:
        check(True, "pin divergente rejeita")
    shadow = shadow_fixture()
    c1 = shadow["sem_modelo"]["counters"]
    check(c1["candidates"] == 2 and c1["inference_calls"] == 0
          and c1["order_send_attempts"] == 0, "shadow sem modelo abstem")
    check(any(r.startswith("feature_ausente")
              for r in c1["abstentions_by_reason"]), "motivo feature ausente")
    c2 = shadow["com_fixture_sem_corte"]["counters"]
    check(c2["inference_calls"] == 1
          and c2["abstentions_by_reason"].get("nenhum_corte_aprovado") == 1,
          "shadow infere e abstem sem corte")
    check(shadow["com_fixture_sem_corte"]["stages"]["execucao"]["status"]
          == "nao_executada", "execucao nao executada distinguida")
    print(f"qf008_reproduction_entrypoint self-test: {n}/{n} OK "
          "(sem fit real, sem ordens)")
    return n


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--fixture-parity", action="store_true")
    parser.add_argument("--shadow-fixture", action="store_true")
    parser.add_argument("--reproduce", action="store_true")
    parser.add_argument("--manifest", type=Path)
    parser.add_argument("--daily-reference", type=Path)
    parser.add_argument("--output-dir", type=Path,
                        default=Path("qf008-reproduction-output"))
    parser.add_argument("--asset", default="WDO", choices=sorted(CALENDAR))
    parser.add_argument("--base-dir", type=Path)
    parser.add_argument("--authorize-real-fit", action="store_true",
                        help="autorizacao explicita do fit com dados reais")
    parser.add_argument("--expected-manifest-sha256",
                        default=RECOVERED_MANIFEST_SHA256)
    parser.add_argument("--expected-daily-sha256",
                        default=RECOVERED_DAILY_SHA256)
    args = parser.parse_args()
    if args.fixture_parity:
        print(json.dumps(fixture_parity(), indent=2, ensure_ascii=False))
    elif args.shadow_fixture:
        print(json.dumps(shadow_fixture(), indent=2, ensure_ascii=False,
                         default=str))
    elif args.reproduce:
        if not args.manifest or not args.daily_reference:
            parser.error("--reproduce exige --manifest e --daily-reference")
        report = run_reproduction(
            args.manifest, args.daily_reference, args.output_dir,
            asset=args.asset,
            authorize_real_fit=args.authorize_real_fit,
            expected_manifest_sha256=args.expected_manifest_sha256,
            expected_daily_sha256=args.expected_daily_sha256,
            base_dir=args.base_dir)
        print(json.dumps(report, indent=2, ensure_ascii=False))
        sys.exit(0 if report["status"] == "executed" else 2)
    else:
        self_test()
