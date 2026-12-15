#!/usr/bin/env python3
"""Mapa de artefatos + reconstrucao por evento dos 22 pregoes Profit QF008.

Chat 7750958201: mapear disponibilidade de probabilidades/outcomes e
artefatos por evento dos 22 pregoes Profit QF008; havendo brutos
verificados, reconstruir dobras e treinar/validar ESSA fonte
separadamente (nunca misturar com MT5; transferencia p/ MT5 so como
challenger com validacao propria). Nao declarar treinamento realizado
se so houver checkpoint agregado.

Mapa (ver ARTIFACT_MAP): probabilidades por evento NAO foram
persistidas -- profit_rf_confidence.fit() descarta estimadores e
probabilidades, retornando so metricas/selective agregados por sessao;
o JSON diario recuperado guarda esses agregados, nao eventos. Outcomes
por evento tambem nao: examples() embute so o rotulo de 10s na linha e
descarta k/lado/precos. Logo, p e outcomes por evento so existem por
RECONSTRUCAO a partir dos 75 CSVs brutos do manifesto pinado, na VM.

Reconstrucao (fonte Profit separada, rotulada):
- scan()/examples() originais intactos; events_from_bins() espelha
  examples() e retem k, lado, features dos 4 bracos e outcomes
  10/30/60/120/300s (VWAP do mini em k+11 -> k+11+h, segundo exato;
  endpoint ausente/fora da janela = cobertura faltante contada, nunca
  imputada; rotulo de 10s identico ao original por aritmetica inteira).
  Equivalencia com examples() e verificada por sessao (contagem,
  ordem, features, rotulo) e reprova divergencia.
- Probabilidades OOS por sessao: walk-forward expansivo original
  (minimo 5 sessoes de treino, sem treino no mesmo dia); p da sessao i
  vem de modelo treinado so em sessoes < i. WDO: 17 sessoes OOS;
  WIN: 4 (calendario de dezembro apenas).
- Dobras p/ o diagnostico de calibracao (qf_calibration_cut_diagnostic):
  blocos cronologicos sobre as sessoes OOS, com embargo de 1 sessao;
  registros de treino sao previsoes OOF (cada uma de modelo anterior a
  sua sessao), nunca scores in-sample -- Platt nao ajusta in-sample.
  WDO: 2 dobras (validacao 4+4 sessoes). WIN: 4 sessoes OOS nao cabem
  treino+embargo+>=3 validacao -> insuficiente declarado, sem dobra
  forcada.
- Horizontes != 10s com p do modelo de 10s sao diagnostico de
  transferencia, nao probabilidade calibrada p/ outro alvo.
- Custos: cenarios 0/1/2 ticks totais; principal operacional = 2
  ticks totais (1 por perna), conforme Chat 7750852691.

Sem fit real sem --authorize-real-fit + manifesto pinado verificado
(hash dos bytes e de cada CSV via scan original). Sem ordens, sem
promocao, campeao/main/Profit intactos, dados brutos nao publicados.
"""
import argparse
import hashlib
import json
import sys
from decimal import Decimal
from pathlib import Path

from profit_rf_confidence import base, examples, history
from profit_rf_multiday import CALENDAR, NOV, DEC, contracts
from profit_rf_pilot import END, scan
from qf008_reproduction_prep import ARMS, HYPERPARAMETERS, validate_manifest

VERSION = "qf-profit-qf008-event-reconstruction-v1"
SOURCE_LABEL = "profit_qf008_reconstruido_separado_nao_mt5"
HORIZONS_S = (10, 30, 60, 120, 300)
MIN_TRAIN_SESSIONS = 5
MANIFEST_SHA256 = (
    "abc548ffc10d7e246784acf777ee24477cb52f42c6f7eed82c012a4f77ef6f46")
DAILY_SHA256 = (
    "ce0948f497d2bd35bc739e563dbd1eaee5d22c1290fcbfdb1f32ed2e9e94129d")

# Disponibilidade por artefato (issue #3: 7735443595, 7739021096,
# 7734673996). "vm_privado" = existe so na VM; nada bruto no GitHub.
ARTIFACT_MAP = {
    "manifest_75_csv": {
        "available": "vm_privado", "sha256": MANIFEST_SHA256,
        "detail": "22 datas; WDO pareado 22 (44 CSV), WIN pareado 9 "
                  "dez (18), INDZ26 nov 13; total 75 CSVs, "
                  "7.767.495.993 bytes, hashes conferidos 75/75"},
    "daily_aggregate_json": {
        "available": "vm_privado", "sha256": DAILY_SHA256,
        "detail": "metricas/selective agregados por sessao/braco; "
                  "SEM probabilidades nem outcomes por evento"},
    "per_event_probabilities": {
        "available": "nao_persistido",
        "detail": "fit() original descarta estimadores e p; so "
                  "reconstruivel reexecutando o walk-forward nos CSVs"},
    "per_event_outcomes": {
        "available": "nao_persistido",
        "detail": "examples() embute so rotulo 10s e descarta "
                  "k/lado/precos; outcomes 10..300s reconstruiveis "
                  "dos precos VWAP/segundo do mini nos CSVs"},
    "final_fit_models_4_arms": {
        "available": "vm_privado",
        "detail": "fit final corte 2026-12-11 exportado "
                  "(qf008-rf-classifier-v1), cut_selected=null; "
                  "NAO gera p OOS das sessoes de treino",
        "file_sha256": {
            "mini_original":
                "d03384dbac3cecf1a927860b2fd7358d7684be7c845e58114c2898442d1624ec",
            "paired_original":
                "93345a5d128858fb38ed0a6aaee2463182854984eb7883856938394a5abc9fd2",
            "mini_extended":
                "decd99049067bfa979bee2d43b55ab925991fa99b26944cc674e64a674bc0859",
            "paired_extended":
                "579d004c20b52b418926168982e33ae730fae74a15c81af960fac6d0bdde6ebc"}},
    "sessions": {
        "WDO": {"paired_dates": list(CALENDAR["WDO"]),
                "oos_dates": list(CALENDAR["WDO"][MIN_TRAIN_SESSIONS:])},
        "WIN": {"paired_dates": list(CALENDAR["WIN"]),
                "oos_dates": list(CALENDAR["WIN"][MIN_TRAIN_SESSIONS:])}},
    "transfer_to_mt5": "somente challenger com validacao propria; "
                       "fontes nunca misturadas silenciosamente",
}


def artifact_map():
    return {"version": VERSION, "source": SOURCE_LABEL,
            "artifacts": ARTIFACT_MAP,
            "training_declared_from_aggregate_only": False,
            "order_permission": False}


def _outcome(prices, k, side, horizon, tick):
    """Outcome VWAP mini k+11 -> k+11+h; None se endpoint ausente."""
    entry_sec, exit_sec = k + 11, k + 11 + horizon
    if exit_sec >= END or entry_sec not in prices or exit_sec not in prices:
        return None
    p, q = prices[entry_sec]
    r, s = prices[exit_sec]
    if q <= 0 or s <= 0:
        return None
    tick_f = float(tick)
    return {"y": int(side * (r * q - p * s) > 0),
            "entry_vwap": (p / q) * tick_f,
            "exit_vwap": (r / s) * tick_f}


def events_from_bins(full, mini, prices, tick):
    """Espelha profit_rf_confidence.examples() retendo identidade.

    Mesmos candidatos/filtros/ordem; cada evento ganha k, lado,
    features por braco e outcomes por horizonte. Cobertura por
    horizonte contada (endpoint ausente nao imputa nem exclui o
    evento dos demais horizontes).
    """
    events = []
    cov = dict(mini_candidates=0, missing_full=0, missing_endpoint=0,
               usable=0,
               outcome_coverage={str(h): 0 for h in HORIZONS_S})
    for k, a in sorted(mini.items()):
        d = a[0] - a[1]
        v = a[0] + a[1]
        if abs(d) * 5 < v or k + 21 >= END:
            continue
        side = 1 if d > 0 else -1
        cov["mini_candidates"] += 1
        b = full.get(k)
        if b is None:
            cov["missing_full"] += 1
            continue
        if k + 11 not in prices or k + 21 not in prices:
            cov["missing_endpoint"] += 1
            continue
        x = base(a, side) + [side]
        y = x + base(b, side)
        z = x + history(mini, k, side)
        feats = (x, y, z, z + base(b, side) + history(full, k, side))
        outcomes = {}
        for h in HORIZONS_S:
            oc = _outcome(prices, k, side, h, tick)
            if oc is not None:
                outcomes[str(h)] = oc
                cov["outcome_coverage"][str(h)] += 1
        events.append({"k": k, "candidate_side": side,
                       "features": {arm: list(feats[i])
                                    for i, arm in enumerate(ARMS)},
                       "label_10s": outcomes["10"]["y"],
                       "outcomes": outcomes})
    cov["usable"] = len(events)
    return events, cov


def check_equivalence(full, mini, prices, tick, events):
    """Eventos reconstruídos == examples() original (ordem/features/y)."""
    rows, cov = examples(full, mini, prices)
    if len(rows) != len(events):
        raise ValueError("equivalencia_contagem_divergente")
    for row, ev in zip(rows, events):
        if row[-1] != ev["label_10s"]:
            raise ValueError("equivalencia_rotulo_divergente")
        for i, arm in enumerate(ARMS):
            if list(row[i]) != ev["features"][arm]:
                raise ValueError(f"equivalencia_features_divergente:{arm}")
    return {"rows": len(rows), "coverage_original": cov, "match": True}


def _sklearn_fit_predict(train_events, test_events, arm):
    from sklearn.ensemble import RandomForestClassifier
    y = [e["label_10s"] for e in train_events]
    if len(y) < 50 or len(set(y)) != 2 or not test_events:
        return None
    model = RandomForestClassifier(**HYPERPARAMETERS)
    model.fit([e["features"][arm] for e in train_events], y)
    return [float(p) for p in
            model.predict_proba([e["features"][arm]
                                 for e in test_events])[:, 1]]


def oos_probabilities(events_by_date, dates, fit_predict=None):
    """p OOS expansivo original: sessao i so com treino em sessoes < i."""
    fit_predict = fit_predict or _sklearn_fit_predict
    out = {}  # (date, arm) -> list[p] alinhada aos eventos da data
    meta = []
    for i, day in enumerate(dates):
        if i < MIN_TRAIN_SESSIONS:
            continue
        train = [e for d in dates[:i] for e in events_by_date.get(d, [])]
        test = events_by_date.get(day, [])
        entry = {"session_date": day, "training_dates": list(dates[:i]),
                 "train_events": len(train), "test_events": len(test),
                 "arms": {}}
        for arm in ARMS:
            p = fit_predict(train, test, arm)
            if p is None or len(p) != len(test) or any(
                    not (0.0 <= v <= 1.0) for v in p):
                entry["arms"][arm] = "insufficient"
                continue
            out[(day, arm)] = p
            entry["arms"][arm] = "trained"
        meta.append(entry)
    return out, meta


def diagnostic_folds(oos_dates):
    """Blocos cronologicos OOS c/ embargo 1; validacao >=3 sessoes.

    WDO (17 OOS): dobra1 treino OOS[0:7] embargo OOS[7] val OOS[8:12];
    dobra2 treino OOS[0:12] embargo OOS[12] val OOS[13:17].
    WIN (4 OOS): insuficiente -> [] com motivo no relatorio.
    """
    n = len(oos_dates)
    if n < 12:
        return []
    folds = []
    for idx, (tr_end, val_start, val_end) in enumerate(
            ((7, 8, 12), (12, 13, 17))):
        if val_end > n:
            break
        folds.append({
            "fold_id": f"profit-qf008-fold{idx + 1}",
            "train_dates": list(oos_dates[:tr_end]),
            "embargo_dates": [oos_dates[tr_end]],
            "validation_dates": list(oos_dates[val_start:val_end])})
    return folds


def build_diagnostic_payload(asset, events_by_date, probs, dates,
                             manifest_sha256):
    """Payload p/ qf_calibration_cut_diagnostic (fonte Profit separada).

    Registros de treino = p OOF; validacao = p OOS expansivo. Cada
    registro carrega model_training_dates da sua sessao (uniao no
    fold p/ o validador). Horizontes !=10s: transferencia rotulada.
    """
    oos_dates = list(dates[MIN_TRAIN_SESSIONS:])
    folds = diagnostic_folds(oos_dates)
    payload_folds, records = [], []
    for fold in folds:
        val_start = fold["validation_dates"][0]
        model_dates = [d for d in dates if d < val_start]
        payload_folds.append({**fold,
                              "model_training_dates": model_dates})
        for split, split_dates in (("train", fold["train_dates"]),
                                   ("validation",
                                    fold["validation_dates"])):
            for day in split_dates:
                train_dates = [d for d in dates if d < day]
                for arm in ARMS:
                    p_list = probs.get((day, arm))
                    if p_list is None:
                        continue
                    for ev, p in zip(events_by_date[day], p_list):
                        records.append({
                            "fold_id": fold["fold_id"], "split": split,
                            "session_date": day,
                            "model_id": f"profit_qf008_{arm}",
                            "track": "qf008", "k": ev["k"],
                            "candidate_side": ev["candidate_side"],
                            "p": p, "p_semantics":
                                "P(lado candidato correto em 10s)",
                            "p_provenance": "oos_expansivo_reconstruido"
                            if split == "validation" else
                            "oof_reconstruido_nao_in_sample",
                            "model_training_dates": train_dates,
                            "source": SOURCE_LABEL,
                            "outcomes": ev["outcomes"]})
    return {"asset": asset,
            "champion_id": "profit_qf008_original",
            "champion_pin": manifest_sha256,
            "data_manifest_sha256": manifest_sha256,
            "source": SOURCE_LABEL,
            "horizon_note": "p treinado p/ 10s; horizontes 30/60/120/300 "
                            "sao diagnostico de transferencia, nao "
                            "probabilidade calibrada p/ outro alvo",
            "costs_note": "cenarios 0/1/2 ticks totais; principal "
                          "operacional 2 ticks totais (1 por perna)",
            "folds": payload_folds, "records": records}


def reconstruct(manifest, asset, *, manifest_sha256,
                authorize_real_fit=False, base_dir=None,
                scan_fn=scan, fit_predict=None):
    """Reconstrucao completa; sem autorizacao nao escaneia nem treina."""
    if asset not in CALENDAR:
        raise ValueError("asset_desconhecido")
    if not authorize_real_fit:
        return {"status": "blocked",
                "blockers": ["autorizacao_explicita_do_fit_real_ausente"],
                "artifact_map": artifact_map(),
                "scan_executed": False, "fit_executed": False,
                "training_declared": False, "order_permission": False}
    validation = validate_manifest(manifest, check_files=True,
                                   base_dir=base_dir)
    if not validation["valid"]:
        raise ValueError(f"manifesto_invalido:{validation['errors']}")
    dates = list(CALENDAR[asset])
    events_by_date, audits = {}, []
    for day in dates:
        full_sym, mini_sym, tick = contracts(asset, day)
        entries = manifest["days"][day]
        f, _, _ = scan_fn(entries[full_sym], day, full_sym, tick, 100)
        m, p, _ = scan_fn(entries[mini_sym], day, mini_sym, tick, 250)
        events, cov = events_from_bins(f, m, p, tick)
        equiv = check_equivalence(f, m, p, tick, events)
        events_by_date[day] = events
        audits.append({"day": day, "full": full_sym, "mini": mini_sym,
                       "coverage": cov, "equivalence": equiv})
    probs, meta = oos_probabilities(events_by_date, dates,
                                    fit_predict=fit_predict)
    payload = build_diagnostic_payload(asset, events_by_date, probs,
                                       dates, manifest_sha256)
    oos_dates = dates[MIN_TRAIN_SESSIONS:]
    return {"status": "executed", "version": VERSION,
            "source": SOURCE_LABEL, "asset": asset,
            "manifest_sha256": manifest_sha256,
            "sessions": dates, "oos_sessions": oos_dates,
            "audits": audits, "oos_meta": meta,
            "diagnostic_folds": [f["fold_id"] for f in payload["folds"]],
            "diagnostic_records": len(payload["records"]),
            "diagnostic_payload": payload,
            "insufficient_reason": None if payload["folds"] else
            f"{len(oos_dates)} sessoes OOS nao cabem treino+embargo+"
            ">=3 validacao; sem dobra forcada",
            "cut_selected": None, "promotion_approved": False,
            "order_permission": False}


def _fixture_bins():
    """Bins/precos sinteticos: candidato, endpoints por horizonte."""
    mini, full, prices = {}, {}, {}
    for k in range(33300, 33300 + 600, 10):
        mini[k] = [300, 100, 0, 0]
        full[k] = [500, 200, 100, 0]
    for sec in range(33300, 33300 + 1000):
        prices[sec] = [5640 * 2 * 10, 10]  # VWAP 5640.0 c/ tick 0.5
    prices[33300 + 11 + 300] = [5650 * 2 * 10, 10]
    # Bin tardio: 10s dentro da janela, 300s alem de END (faltante).
    mini[50000] = [300, 100, 0, 0]
    full[50000] = [500, 200, 100, 0]
    prices[50011] = [5640 * 2 * 10, 10]
    prices[50021] = [5640 * 2 * 10, 10]
    return full, mini, prices


def self_test():
    n = 0

    def check(cond, label):
        nonlocal n
        assert cond, label
        n += 1

    amap = artifact_map()
    check(amap["artifacts"]["per_event_probabilities"]["available"]
          == "nao_persistido", "p por evento nao persistido mapeado")
    check(len(amap["artifacts"]["sessions"]["WDO"]["oos_dates"]) == 17
          and len(amap["artifacts"]["sessions"]["WIN"]["oos_dates"]) == 4,
          "sessoes OOS WDO17 WIN4")
    blocked = reconstruct({}, "WDO", manifest_sha256=MANIFEST_SHA256)
    check(blocked["status"] == "blocked"
          and blocked["fit_executed"] is False, "sem autorizacao bloqueia")
    full, mini, prices = _fixture_bins()
    events, cov = events_from_bins(full, mini, prices, Decimal("0.5"))
    check(cov["usable"] == len(events) > 0, "eventos fixture")
    check(check_equivalence(full, mini, prices, Decimal("0.5"),
                            events)["match"], "equivalencia examples()")
    ev0 = events[0]
    check(ev0["k"] == 33300 and ev0["candidate_side"] == 1
          and [len(ev0["features"][a]) for a in ARMS] == [4, 7, 14, 27],
          "identidade e dimensoes 4/7/14/27")
    check(ev0["outcomes"]["10"]["y"] == 0
          and ev0["outcomes"]["300"]["y"] == 1
          and ev0["outcomes"]["300"]["exit_vwap"] == 5650.0,
          "outcomes por horizonte VWAP")
    # Endpoint longo alem de END = cobertura faltante, evento preservado.
    check(cov["outcome_coverage"]["300"]
          == cov["outcome_coverage"]["10"] - 1
          and "300" not in events[-1]["outcomes"]
          and "10" in events[-1]["outcomes"],
          "horizonte longo faltante contado sem excluir evento")
    # Dobras: WDO 17 OOS -> 2; WIN 4 OOS -> insuficiente.
    wdo_oos = list(CALENDAR["WDO"][5:])
    folds = diagnostic_folds(wdo_oos)
    check(len(folds) == 2
          and folds[0]["validation_dates"] == wdo_oos[8:12]
          and folds[1]["validation_dates"] == wdo_oos[13:17]
          and all(len(f["embargo_dates"]) == 1 for f in folds),
          "dobras WDO com embargo")
    check(diagnostic_folds(list(CALENDAR["WIN"][5:])) == [],
          "WIN insuficiente sem dobra forcada")
    # Payload OOF/OOS com fit injetado (sem sklearn/mercado).
    dates = list(CALENDAR["WDO"])
    ev_by_date = {d: events[:3] for d in dates}

    def fake_fit(train, test, arm):
        return [0.55] * len(test)

    probs, meta = oos_probabilities(ev_by_date, dates,
                                    fit_predict=fake_fit)
    check(len(meta) == 17
          and all(m["training_dates"][-1] < m["session_date"]
                  for m in meta), "p OOS so com treino anterior")
    payload = build_diagnostic_payload("WDO", ev_by_date, probs, dates,
                                       MANIFEST_SHA256)
    check(payload["records"]
          and all(r["source"] == SOURCE_LABEL
                  for r in payload["records"])
          and all(max(r["model_training_dates"]) < r["session_date"]
                  for r in payload["records"]),
          "payload fonte separada sem treino na propria sessao")
    train_recs = [r for r in payload["records"] if r["split"] == "train"]
    check(train_recs and all(
        r["p_provenance"].startswith("oof") for r in train_recs),
        "treino OOF nao in-sample p/ Platt")
    # Payload aceito pelo validador do diagnostico de calibracao.
    from qf_calibration_cut_diagnostic import _validate
    _validate(payload)
    check(True, "payload valida no diagnostico")
    print(f"qf_profit_qf008_event_reconstruction self-test: {n}/{n} OK "
          "(fixture, sem fit real, sem ordens)")
    return n


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--artifact-map", action="store_true")
    ap.add_argument("--manifest", type=Path)
    ap.add_argument("--asset", default="WDO", choices=sorted(CALENDAR))
    ap.add_argument("--base-dir", type=Path)
    ap.add_argument("--authorize-real-fit", action="store_true")
    ap.add_argument("--expected-manifest-sha256",
                    default=MANIFEST_SHA256)
    ap.add_argument("--out", type=Path,
                    help="grava payload diagnostico (privado, na VM)")
    args = ap.parse_args(argv)
    if args.artifact_map:
        print(json.dumps(artifact_map(), indent=2, ensure_ascii=False))
        return 0
    if args.manifest:
        raw = args.manifest.read_bytes()
        digest = hashlib.sha256(raw).hexdigest()
        if digest != args.expected_manifest_sha256:
            print(f"pin_externo_divergente:{digest}", file=sys.stderr)
            return 2
        result = reconstruct(
            json.loads(raw.decode("utf-8")), args.asset,
            manifest_sha256=digest,
            authorize_real_fit=args.authorize_real_fit,
            base_dir=args.base_dir)
        payload = result.pop("diagnostic_payload", None)
        if payload is not None and args.out:
            args.out.write_text(json.dumps(payload, ensure_ascii=False),
                                encoding="utf-8")
            result["diagnostic_payload_out"] = str(args.out)
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return 0 if result["status"] == "executed" else 2
    self_test()
    return 0


if __name__ == "__main__":
    sys.exit(main())
