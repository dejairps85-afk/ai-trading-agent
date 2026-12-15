#!/usr/bin/env python3
"""Calibracao, inferencia SHADOW e universo comum MT5 (Chat 7742214704).

Tres pecas, nenhuma com superficie de ordem:
1) Diagnostico de calibracao: Brier, log-loss, curva de confiabilidade
   (bins de probabilidade com n, media prevista, frequencia observada),
   ECE/MCE, comparacao com baseline constante (taxa do treino) e
   agregacao walk-forward por janela (cada janela: treino estritamente
   anterior + embargo; nunca selecionar corte no teste).
2) Inferencia SHADOW de modelos pinados (schema observavel
   qf-mt5-observable-rf-v1 e qf008-rf-classifier-v1): pin externo
   obrigatorio fail-closed, probabilidade/distribuicao/confianca,
   candidatos e abstencoes por motivo, latencia de decisao medida,
   markout posterior OPCIONAL so com desfecho fornecido depois (nunca
   antecipado). Sem order_check/order_send, sem forcar compra/venda;
   cut_selected=None sempre (cortes so reportados).
3) Universo comum como experimento SEPARADO e pre-registrado: alinha
   trilhas por (sessao, bin) com alvo alinhado declarado, compara
   metricas/calibracao no mesmo conjunto; nao funde trilhas nem muda
   resultados anteriores. Bits BUY/SELL = hipotese do provedor, nao
   agressao comprovada; 0x400/0x500 sem semantica conhecida.
Custos declarados WIN R$1 / WDO R$2,40 ida/volta quando markout dado.
Sem promocao, sem ordens reais.
"""
import argparse, hashlib, json, math, struct, time
from collections import Counter

VERSION = "qf-mt5-calibration-shadow-v1"
CUTS = (0.60, 0.65, 0.70, 0.75)
FEES = {"WIN": 1.00, "WDO": 2.40}
SCHEMAS = ("qf-mt5-observable-rf-v1", "qf008-rf-classifier-v1")


def _canonical_sha256(obj):
    return hashlib.sha256(json.dumps(
        obj, sort_keys=True, separators=(",", ":"),
        ensure_ascii=False).encode()).hexdigest()


def _check_pairs(y, p):
    if not y or len(y) != len(p):
        raise ValueError("y_p_ausentes_ou_desalinhados")
    for yi, pi in zip(y, p):
        if yi not in (0, 1) or isinstance(pi, bool) or \
                not isinstance(pi, (int, float)) or not math.isfinite(pi) \
                or not 0.0 <= pi <= 1.0:
            raise ValueError("y_ou_probabilidade_invalida")


def calibration_report(y, p, *, baseline_rate=None, n_bins=10):
    """Brier/log-loss/confiabilidade vs baseline constante."""
    _check_pairs(y, p)
    if n_bins < 2:
        raise ValueError("n_bins_minimo_2")
    n = len(y)
    eps = 1e-15
    brier = sum((pi - yi) ** 2 for yi, pi in zip(y, p)) / n
    logloss = -sum(yi * math.log(max(pi, eps)) +
                   (1 - yi) * math.log(max(1 - pi, eps))
                   for yi, pi in zip(y, p)) / n
    acc = sum(1 for yi, pi in zip(y, p) if (pi >= 0.5) == bool(yi)) / n
    bins = []
    ece = mce = 0.0
    for b in range(n_bins):
        lo, hi = b / n_bins, (b + 1) / n_bins
        idx = [i for i, pi in enumerate(p)
               if lo <= pi < hi or (b == n_bins - 1 and pi == 1.0)]
        if not idx:
            bins.append({"bin": [lo, hi], "n": 0, "mean_predicted": None,
                         "observed_frequency": None, "gap": None})
            continue
        mp = sum(p[i] for i in idx) / len(idx)
        of = sum(y[i] for i in idx) / len(idx)
        gap = abs(mp - of)
        ece += len(idx) / n * gap
        mce = max(mce, gap)
        bins.append({"bin": [lo, hi], "n": len(idx),
                     "mean_predicted": mp, "observed_frequency": of,
                     "gap": gap})
    out = {"n": n, "positive_rate": sum(y) / n, "accuracy_at_0.5": acc,
           "brier": brier, "log_loss": logloss, "ece": ece, "mce": mce,
           "reliability_bins": bins,
           "probability_calibrated_claim": False,
           "note": "diagnostico; nao recalibrar nem selecionar corte aqui"}
    if baseline_rate is not None:
        if not 0.0 < baseline_rate < 1.0:
            raise ValueError("baseline_rate_fora_de_0_1")
        base = calibration_report(y, [baseline_rate] * n, n_bins=n_bins)
        out["baseline_constant"] = {
            "rate": baseline_rate, "brier": base["brier"],
            "log_loss": base["log_loss"],
            "accuracy_at_0.5": base["accuracy_at_0.5"],
            "brier_skill_vs_baseline": 1 - brier / base["brier"]
            if base["brier"] else None,
            "log_loss_delta_vs_baseline": logloss - base["log_loss"]}
    return out


def walk_forward_calibration(windows):
    """Agrega janelas walk-forward pre-declaradas.

    Cada janela: {train_dates, embargo_dates, test_date, y, p,
    baseline_rate}. Exige treino/embargo estritamente anteriores ao
    teste e datas de teste unicas/ordenadas (sem leakage/selecao).
    """
    if not windows:
        raise ValueError("sem_janelas")
    seen, reports, all_y, all_p = [], [], [], []
    for w in windows:
        td, ed, test = (list(w["train_dates"]), list(w.get("embargo_dates")
                        or []), w["test_date"])
        if not td or max(td) >= test or (ed and (max(ed) >= test
                                                 or min(ed) <= max(td))):
            raise ValueError("janela_com_leakage_ou_embargo_invalido")
        if seen and test <= seen[-1]:
            raise ValueError("testes_nao_ordenados_ou_duplicados")
        seen.append(test)
        rep = calibration_report(w["y"], w["p"],
                                 baseline_rate=w.get("baseline_rate"))
        rep.update(train_dates=td, embargo_dates=ed, test_date=test)
        reports.append(rep)
        all_y += list(w["y"]); all_p += list(w["p"])
    return {"version": VERSION, "windows": reports,
            "pooled": calibration_report(all_y, all_p),
            "cut_selected": None,
            "note": "pooled descritivo entre janelas; sem selecao de corte"}


def load_pinned_model(manifest, expected_sha256, allow_fixture=False):
    """Modelo pinado fail-closed (observavel ou QF008); sem ordens."""
    if not isinstance(manifest, dict) or \
            manifest.get("schema") not in SCHEMAS:
        raise ValueError("schema_nao_suportado")
    if manifest.get("config_profile") == "fixture" and not allow_fixture:
        raise ValueError("fixture_nao_autorizada")
    if manifest.get("order_permission") or \
            manifest.get("promotion_approved"):
        raise ValueError("modelo_com_permissao_indevida")
    body = {k: v for k, v in manifest.items() if k != "manifest_sha256"}
    if _canonical_sha256(body) != manifest.get("manifest_sha256"):
        raise ValueError("manifest_sha256_autocontido_divergente")
    if expected_sha256 != manifest["manifest_sha256"]:
        raise ValueError("pin_externo_divergente")
    if not manifest.get("feature_names") or not manifest.get("trees"):
        raise ValueError("modelo_sem_features_ou_arvores")
    return manifest


def _predict(manifest, vector):
    names = manifest["feature_names"]
    if len(vector) != len(names):
        raise ValueError("vetor_tamanho_divergente")
    x = []
    for v in vector:
        if isinstance(v, bool) or not isinstance(v, (int, float)) or \
                not math.isfinite(v):
            raise ValueError("feature_nao_finita")
        x.append(struct.unpack("f", struct.pack("f", float(v)))[0])
    total = [0.0, 0.0]
    for tree in manifest["trees"]:
        node = tree["nodes"][0]
        while "leaf_counts" not in node:
            node = tree["nodes"][node["left"] if x[node["feature"]]
                                 <= node["threshold"] else node["right"]]
        c = node["leaf_counts"]
        s = c[0] + c[1]
        total[0] += c[0] / s; total[1] += c[1] / s
    n = len(manifest["trees"])
    return total[1] / n


def shadow_inference(models, records, *, outcomes=None):
    """Inferencia SHADOW continua (batch de registros fechados).

    models: {nome: (manifest, pin)}; records: [{key, session, bin,
    features: {nome_modelo: vetor|None}, quality}]. Registra por modelo
    probabilidades, distribuicao, candidatos/abstencoes por corte
    reportado, latencia e (se outcomes {key: {y, markout_brl}}) markout
    posterior sem sobrepor nao calculado aqui. NENHUMA ordem.
    """
    loaded = {name: load_pinned_model(m, pin, allow_fixture=True)
              for name, (m, pin) in models.items()}
    per = {name: {"probabilities": [], "abstentions": Counter(),
                  "candidates_by_cut": {str(c): 0 for c in CUTS},
                  "latency_ms": [], "keys": []} for name in loaded}
    for rec in records:
        for name, manifest in loaded.items():
            vec = (rec.get("features") or {}).get(name)
            if vec is None:
                per[name]["abstentions"]["features_ausentes"] += 1
                continue
            t0 = time.perf_counter()
            try:
                p = _predict(manifest, vec)
            except ValueError as exc:
                per[name]["abstentions"][str(exc)] += 1
                continue
            per[name]["latency_ms"].append(
                (time.perf_counter() - t0) * 1000)
            per[name]["probabilities"].append(p)
            per[name]["keys"].append(rec["key"])
            for c in CUTS:
                if p >= c or p <= 1 - c:
                    per[name]["candidates_by_cut"][str(c)] += 1
    out = {"version": VERSION, "mode": "shadow_only", "orders_sent": 0,
           "order_permission": False, "cut_selected": None,
           "records": len(records), "models": {}}
    for name, d in per.items():
        probs = d["probabilities"]
        entry = {"inferences": len(probs),
                 "abstentions": dict(d["abstentions"]),
                 "candidates_by_cut_reported_only": d["candidates_by_cut"],
                 "probability_distribution": (
                     {"min": min(probs), "max": max(probs),
                      "mean": sum(probs) / len(probs),
                      "share_ge_0.60": sum(p >= 0.60 for p in probs)
                      / len(probs),
                      "share_le_0.40": sum(p <= 0.40 for p in probs)
                      / len(probs)} if probs else None),
                 "decision_latency_ms": (
                     {"mean": sum(d["latency_ms"]) / len(d["latency_ms"]),
                      "max": max(d["latency_ms"])}
                     if d["latency_ms"] else None)}
        if outcomes:
            pairs = [(outcomes[k]["y"], p) for k, p in
                     zip(d["keys"], probs) if k in outcomes]
            if pairs:
                entry["posterior_calibration"] = calibration_report(
                    [a for a, _ in pairs], [b for _, b in pairs])
            marks = [outcomes[k]["markout_brl"] for k in d["keys"]
                     if k in outcomes and "markout_brl" in outcomes[k]]
            if marks:
                entry["posterior_markout_brl_sum"] = sum(marks)
                entry["markout_note"] = ("posterior fornecido; nao fill, "
                                         "nao antecipado, sem ordem")
        out["models"][name] = entry
    return out


def common_universe_experiment(tracks, *, target_definition):
    """Experimento SEPARADO: trilhas no mesmo universo/alvo alinhado.

    tracks: {nome: {(sessao,bin): (y, p)}}. Intersecao das chaves;
    exige y identico entre trilhas na intersecao (alvo alinhado).
    """
    if len(tracks) < 2 or not target_definition:
        raise ValueError("exige_2_trilhas_e_alvo_declarado")
    keys = None
    for name, rows in tracks.items():
        ks = set(rows)
        keys = ks if keys is None else keys & ks
    keys = sorted(keys or [])
    if not keys:
        raise ValueError("universo_comum_vazio")
    ys = {}
    for k in keys:
        vals = {tracks[name][k][0] for name in tracks}
        if len(vals) != 1:
            raise ValueError("alvo_divergente_entre_trilhas:" + str(k))
        ys[k] = vals.pop()
    y = [ys[k] for k in keys]
    return {"version": VERSION, "experiment": "universo_comum_separado",
            "target_definition": target_definition,
            "common_keys": len(keys),
            "coverage_by_track": {name: {"keys": len(rows),
                                         "in_common": len(keys)}
                                  for name, rows in tracks.items()},
            "tracks": {name: calibration_report(
                y, [rows[k][1] for k in keys]) for name, rows in
                tracks.items()},
            "cut_selected": None,
            "note": "comparacao no mesmo universo; nao funde trilhas, "
                    "nao altera resultados anteriores, sem ordem"}


def _fixture_model(nfeat=2):
    manifest = {"schema": "qf-mt5-observable-rf-v1",
                "config_profile": "fixture",
                "feature_names": ["f%d" % i for i in range(nfeat)],
                "classes": [0, 1], "cut_selected": None,
                "promotion_approved": False, "order_permission": False,
                "trees": [{"nodes": [
                    {"feature": 0, "threshold": 0.5, "left": 1,
                     "right": 2, "counts": [10.0, 10.0]},
                    {"leaf_counts": [8.0, 2.0]},
                    {"leaf_counts": [2.0, 8.0]}]}]}
    manifest["manifest_sha256"] = _canonical_sha256(manifest)
    return manifest


def self_test():
    checks = []
    def check(cond, label):
        checks.append(label)
        assert cond, label
    y, p = [0, 0, 1, 1], [0.1, 0.4, 0.6, 0.9]
    rep = calibration_report(y, p, baseline_rate=0.5)
    check(abs(rep["brier"] - 0.085) < 1e-12, "brier_conhecido")
    check(rep["baseline_constant"]["brier"] == 0.25, "baseline_brier")
    check(rep["reliability_bins"][1]["n"] == 1 and
          rep["reliability_bins"][9]["observed_frequency"] == 1.0,
          "reliability_bins")
    check(rep["ece"] > 0 and rep["log_loss"] < math.log(2), "ece_logloss")
    wf = walk_forward_calibration([
        {"train_dates": ["2026-12-04"], "embargo_dates": ["2026-12-07"],
         "test_date": "2026-12-08", "y": y, "p": p, "baseline_rate": 0.5},
        {"train_dates": ["2026-12-04", "2026-12-08"],
         "embargo_dates": ["2026-12-09"], "test_date": "2026-12-10",
         "y": y, "p": p, "baseline_rate": 0.5}])
    check(len(wf["windows"]) == 2 and wf["pooled"]["n"] == 8, "walk_forward")
    try:
        walk_forward_calibration([{"train_dates": ["2026-12-10"],
                                   "test_date": "2026-12-10",
                                   "y": y, "p": p}])
        check(False, "leakage_recusado")
    except ValueError:
        check(True, "leakage_recusado")
    model = _fixture_model()
    shadow = shadow_inference(
        {"obs": (model, model["manifest_sha256"])},
        [{"key": "a", "features": {"obs": [0.0, 1.0]}},
         {"key": "b", "features": {"obs": [1.0, 1.0]}},
         {"key": "c", "features": {"obs": None}}],
        outcomes={"a": {"y": 0, "markout_brl": -2.40},
                  "b": {"y": 1, "markout_brl": 7.60}})
    check(shadow["orders_sent"] == 0 and
          shadow["models"]["obs"]["inferences"] == 2 and
          shadow["models"]["obs"]["abstentions"]["features_ausentes"] == 1,
          "shadow_abstencao_sem_ordem")
    check(abs(shadow["models"]["obs"]["posterior_markout_brl_sum"]
              - 5.20) < 1e-9,
          "markout_posterior")
    try:
        load_pinned_model(model, "0" * 64, allow_fixture=True)
        check(False, "pin_recusado")
    except ValueError:
        check(True, "pin_recusado")
    common = common_universe_experiment(
        {"obs": {("s", 1): (1, 0.9), ("s", 2): (0, 0.2), ("s", 3): (1, 0.7)},
         "bits": {("s", 1): (1, 0.6), ("s", 2): (0, 0.4)}},
        target_definition="vwap_k11_k21_sobe")
    check(common["common_keys"] == 2 and
          common["tracks"]["obs"]["brier"] <
          common["tracks"]["bits"]["brier"], "universo_comum")
    try:
        common_universe_experiment(
            {"a": {("s", 1): (1, 0.9)}, "b": {("s", 1): (0, 0.9)}},
            target_definition="x")
        check(False, "alvo_divergente_recusado")
    except ValueError:
        check(True, "alvo_divergente_recusado")
    print("qf_mt5_calibration_shadow self-test: %d/%d OK"
          % (len(checks), len(checks)))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--shadow-json",
                    help="JSON {models:{nome:{manifest,pin}},records:[...]}")
    ap.add_argument("--output")
    args = ap.parse_args(argv)
    if args.self_test:
        return self_test()
    if args.shadow_json:
        with open(args.shadow_json) as fh:
            payload = json.load(fh)
        models = {n: (v["manifest"], v["pin"])
                  for n, v in payload["models"].items()}
        out = shadow_inference(models, payload["records"],
                               outcomes=payload.get("outcomes"))
        text = json.dumps(out, indent=2, ensure_ascii=False)
        if args.output:
            with open(args.output, "w") as fh:
                fh.write(text)
        print(text)
        return 0
    ap.error("use --self-test ou --shadow-json")


if __name__ == "__main__":
    raise SystemExit(main())
