#!/usr/bin/env python3
"""Analise dos resultados da reconstrucao Profit QF008 (Chat 7751109751).

Consome o JSON de qf_calibration_cut_diagnostic.py (e, opcionalmente,
o payload de previsoes OOF/OOS) e produz a leitura auditavel:

- Horizonte nativo = 10s (alvo treinado do QF008 e do observavel).
  Horizontes 30/60/120/300s usam p treinado para 10s: sao
  DIAGNOSTICO DE TRANSFERENCIA. O Platt por dobra reajustado ao y do
  horizonte no treino calibra a escala, mas NAO transforma p em
  probabilidade treinada para outro alvo. Transferencia nunca congela
  challenger; so gera hipotese para treino proprio com labels do
  horizonte e validacao separada.
- Contagem de comparacoes multiplas (modelos x horizontes x cortes):
  a validacao historica e conjunto de SELECAO, nao holdout intocado;
  o melhor de centenas de combinacoes carrega vies de selecao mesmo
  com criterios pre-registrados.
- Se nao houver challenger: ranking dos candidatos mais proximos com
  os checks que falharam, por modelo/horizonte/corte (Platt, cenario
  principal 2 ticks totais).
- Se houver challenger em horizonte nativo: manifesto de congelamento
  prospectivo. O diagnostico guarda um Platt POR DOBRA; congelar exige
  UM calibrador final. Com o payload, ele e reajustado em TODOS os
  registros OOF/OOS historicos do modelo escolhido (treino+validacao,
  p fora da amostra de cada sessao) e congelado com hash; sem payload,
  o congelamento fica pendente e nada e declarado congelado.
- Consistencia por sessao de validacao do candidato escolhido/proximo
  (payload opcional): eventos e liquido por sessao, sem sobreposicao.

Sem fit de modelo, sem promocao, sem ordens, sem misturar Profit/MT5.
Sessoes vistas 14-15/12 recusadas se presentes no diagnostico.
"""
import argparse, hashlib, json, math, os, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import qf_calibration_cut_diagnostic as diag

VERSION = "qf-reconstruction-analysis-v1"
NATIVE_HORIZON_S = 10
SEEN = {"2026-12-14", "2026-12-15"}


def _canon(x):
    return json.dumps(x, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False).encode()


def _sha(x):
    return hashlib.sha256(_canon(x)).hexdigest()


def _main_econ(cut_row, main_slip):
    return cut_row["scenarios_slippage_ticks_total"][str(main_slip)]


def _checks(horizon_block, cut_row, main_slip):
    main = _main_econ(cut_row, main_slip)
    ci = (main.get("uncertainty") or {}).get("ci95_mean_net_brl")
    cal = horizon_block["calibration_platt_train_only"]
    skill = (cal.get("baseline_constant") or {}).get(
        "brier_skill_vs_baseline")
    return {
        "min_events": main["events"] >= diag.MIN_EVENTS,
        "min_event_sessions":
            main["event_sessions"] >= diag.MIN_EVENT_SESSIONS,
        "brier_skill_positive": bool(skill) and skill > 0,
        "ece_within_limit": cal["ece"] <= diag.MAX_ECE,
        "mean_net_positive": bool(main["mean_net_brl"])
        and main["mean_net_brl"] > 0,
        "ci95_lower_positive": bool(ci) and ci[0] > 0}, main, ci


def analyse(report, payload=None):
    if report.get("version") != diag.VERSION:
        raise ValueError("versao_diagnostico_inesperada")
    if report.get("promotion_approved") or report.get("order_permission"):
        raise ValueError("diagnostico_com_promocao_ou_ordem_recusado")
    seen = set((report.get("inventory") or {}).get(
        "seen_sessions_present") or [])
    if seen & SEEN:
        raise ValueError("sessoes_vistas_presentes:" + ",".join(sorted(seen)))
    main_slip = report.get("main_slippage_ticks_total")
    if main_slip != diag.MAIN_SLIPPAGE_TICKS:
        raise ValueError("cenario_principal_nao_e_2_ticks_totais")
    rows, candidates = [], []
    n_models = 0
    for key, model in sorted((report.get("models") or {}).items()):
        n_models += 1
        for h_str, block in sorted((model.get("horizons") or {}).items(),
                                   key=lambda kv: int(kv[0])):
            horizon = int(h_str)
            native = horizon == NATIVE_HORIZON_S
            if block.get("status") != "ok":
                rows.append({"model": key, "horizon_s": horizon,
                             "role": "native" if native else
                             "transfer_diagnostic_only",
                             "status": block.get("status"),
                             "missing_outcomes_validation":
                                 block.get("missing_outcomes_validation")})
                continue
            cal_raw, cal_platt = (block["calibration_raw"],
                                  block["calibration_platt_train_only"])
            platt_cuts = [c for c in block["cuts"]
                          if c["probability"] == "platt"]
            best = None
            for c in platt_cuts:
                checks, main, ci = _checks(block, c, main_slip)
                cand = {"model": key, "model_id": model["model_id"],
                        "track": model["track"], "horizon_s": horizon,
                        "role": "native" if native else
                        "transfer_diagnostic_only",
                        "freeze_eligible": native,
                        "cut": c["cut"], "checks": checks,
                        "checks_passed": sum(checks.values()),
                        "failed_checks": sorted(
                            k for k, v in checks.items() if not v),
                        "events": main["events"],
                        "event_sessions": main["event_sessions"],
                        "mean_net_brl": main["mean_net_brl"],
                        "net_brl": main["net_brl"],
                        "max_drawdown_brl": main["max_drawdown_brl"],
                        "ci95_mean_net_brl": ci,
                        "coverage": c["coverage"]}
                candidates.append(cand)
                if main["events"] >= diag.MIN_EVENTS and (
                        best is None or (main["mean_net_brl"] or -1e18)
                        > (best["mean_net_brl"] or -1e18)):
                    best = cand
            rows.append({
                "model": key, "horizon_s": horizon,
                "role": "native" if native else
                "transfer_diagnostic_only",
                "status": "ok",
                "validation_records": block["validation_records"],
                "missing_outcomes_validation":
                    block["missing_outcomes_validation"],
                "validation_sessions": block["validation_sessions"],
                "brier_raw": cal_raw["brier"],
                "brier_platt": cal_platt["brier"],
                "brier_skill_platt_vs_constant":
                    (cal_platt.get("baseline_constant") or {}).get(
                        "brier_skill_vs_baseline"),
                "ece_raw": cal_raw["ece"], "ece_platt": cal_platt["ece"],
                "confidence_q95_platt":
                    block["confidence_distribution_platt"].get("q95"),
                "confidence_max_platt":
                    block["confidence_distribution_platt"].get("max"),
                "best_platt_cut_min_events": best})
    comparisons = n_models * len(diag.HORIZONS_S) * len(diag.CUTS)
    challenger = report.get("challenger")
    verdict, freeze = None, None
    if challenger and challenger["horizon_s"] != NATIVE_HORIZON_S:
        verdict = {
            "status": "freeze_blocked_transfer_horizon",
            "detail": "challenger selecionado em horizonte de "
                      "transferencia (%ss) com p treinado para 10s; nao "
                      "congela nem promove. Hipotese exige treino com "
                      "labels do horizonte e validacao propria."
                      % challenger["horizon_s"],
            "challenger": challenger}
    elif challenger:
        freeze = _freeze_manifest(report, challenger, payload)
        verdict = {"status": freeze["status"],
                   "detail": freeze["detail"],
                   "challenger_id": challenger["challenger_id"]}
    else:
        verdict = {"status": "no_challenger",
                   "detail": report.get("challenger_blocker"),
                   "champion_unchanged": True}
    closest = sorted(
        candidates,
        key=lambda c: (-c["checks_passed"],
                       -(c["ci95_mean_net_brl"][0]
                         if c["ci95_mean_net_brl"] else -1e18),
                       -c["events"], c["horizon_s"], c["cut"]))[:8]
    out = {"version": VERSION, "asset": report["asset"],
           "diagnostic_input_sha256": report.get("input_sha256"),
           "data_manifest_sha256": report.get("data_manifest_sha256"),
           "native_horizon_s": NATIVE_HORIZON_S,
           "transfer_horizons_s": [h for h in diag.HORIZONS_S
                                   if h != NATIVE_HORIZON_S],
           "transfer_note": "p treinado para 10s; Platt por dobra "
                            "reajustado ao y do horizonte calibra escala, "
                            "nao cria probabilidade treinada p/ outro alvo",
           "multiple_comparisons": {
               "models": n_models, "horizons": len(diag.HORIZONS_S),
               "cuts": len(diag.CUTS), "platt_combinations": comparisons,
               "note": "validacao historica e conjunto de selecao; "
                       "melhor combinacao carrega vies de selecao"},
           "main_slippage_ticks_total": main_slip,
           "rows": rows, "closest_candidates": closest,
           "verdict": verdict, "freeze_manifest": freeze,
           "promotion_approved": False, "order_permission": False,
           "orders_sent": 0,
           "note": "markout VWAP nao e fill; R$0 sem eventos nao e "
                   "ganho; fonte Profit separada da MT5"}
    focus = None
    if challenger and challenger["horizon_s"] == NATIVE_HORIZON_S:
        focus = (challenger["model_id"] + "|" + challenger["track"],
                 challenger["horizon_s"], challenger["cut"])
    elif closest:
        focus = (closest[0]["model"], closest[0]["horizon_s"],
                 closest[0]["cut"])
    if payload is not None and focus:
        out["focus_session_consistency"] = _session_consistency(
            report, payload, focus)
    return out


def _freeze_manifest(report, challenger, payload):
    base = {"challenger_id": challenger["challenger_id"],
            "config_sha256": challenger["config_sha256"],
            "parent_champion_id": challenger["parent_champion_id"],
            "parent_champion_pin": challenger["parent_champion_pin"],
            "model_id": challenger["model_id"],
            "track": challenger["track"],
            "horizon_s": challenger["horizon_s"],
            "cut": challenger["cut"],
            "probability": "platt_final_frozen",
            "data_manifest_sha256": challenger["data_manifest_sha256"],
            "diagnostic_input_sha256": report.get("input_sha256"),
            "economics_main": {"asset": report["asset"],
                               "slippage_ticks_total":
                                   diag.MAIN_SLIPPAGE_TICKS,
                               **diag.ECONOMICS[report["asset"]]},
            "seen_sessions_excluded": sorted(SEEN),
            "scope": "prospective_only_next_untouched_session",
            "promotion_approved": False, "order_permission": False}
    if payload is None:
        base.update({"status": "freeze_pending_final_calibrator",
                     "detail": "diagnostico tem Platt por dobra; congelar "
                               "exige payload p/ calibrador final unico "
                               "sobre p OOF/OOS historicos. Nada "
                               "declarado congelado sem isso.",
                     "calibrations_by_fold":
                         challenger["calibrations_by_fold"]})
        return base
    recs = [r for r in payload["records"]
            if r["model_id"] == challenger["model_id"]
            and r["track"] == challenger["track"]
            and str(NATIVE_HORIZON_S) in (r.get("outcomes") or {})]
    if not recs:
        raise ValueError("payload_sem_registros_do_challenger")
    if {r["session_date"] for r in recs} & SEEN:
        raise ValueError("payload_com_sessoes_vistas")
    cal = diag.fit_platt(
        [r["outcomes"][str(NATIVE_HORIZON_S)]["y"] for r in recs],
        [r["p"] for r in recs])
    base.update({"status": "frozen_prospective_only",
                 "detail": "calibrador final unico reajustado sobre p "
                           "OOF/OOS historicos (treino+validacao); "
                           "congelado antes de sessao nova, sem promocao",
                 "final_calibrator": cal,
                 "final_calibrator_records": len(recs),
                 "final_calibrator_sessions": sorted(
                     {r["session_date"] for r in recs})})
    base["freeze_manifest_sha256"] = _sha(base)
    return base


def _session_consistency(report, payload, focus):
    model_key, horizon, cut = focus
    model_id, track = model_key.split("|", 1)
    block = report["models"][model_key]["horizons"][str(horizon)]
    cals = block["calibrations_by_fold"]
    events = []
    for r in payload["records"]:
        if (r["model_id"], r["track"], r["split"]) != \
                (model_id, track, "validation"):
            continue
        oc = (r.get("outcomes") or {}).get(str(horizon))
        if not oc or r["fold_id"] not in cals:
            continue
        p = diag.apply_platt(cals[r["fold_id"]], r["p"])
        side, conf = diag._direction_confidence(
            track, p, r.get("candidate_side"))
        if conf < cut:
            continue
        gross = side * (oc["exit_vwap"] - oc["entry_vwap"]) \
            * diag.ECONOMICS[report["asset"]]["point_brl"]
        events.append((r["session_date"], r["k"], horizon, gross))
    econ = diag._economics(events, report["asset"],
                           diag.MAIN_SLIPPAGE_TICKS)
    by_session = econ.pop("_by_session")
    return {"model": model_key, "horizon_s": horizon, "cut": cut,
            "role": "native" if horizon == NATIVE_HORIZON_S else
            "transfer_diagnostic_only",
            "events": econ["events"], "net_brl": econ["net_brl"],
            "by_session": {s: {"events": len(v), "net_brl": sum(v)}
                           for s, v in sorted(by_session.items())},
            "sessions_positive": sum(1 for v in by_session.values()
                                     if sum(v) > 0),
            "sessions_total": len(by_session)}


def render_markdown(out):
    lines = ["# Analise reconstrucao QF008 (%s)" % out["asset"], "",
             "Horizonte nativo %ss; %s = transferencia diagnostica "
             "(p de 10s)." % (out["native_horizon_s"],
                              out["transfer_horizons_s"]),
             "Comparacoes Platt examinadas: %d (validacao = selecao)."
             % out["multiple_comparisons"]["platt_combinations"], "",
             "| modelo | horiz. | papel | n val | Brier cru/Platt | "
             "skill | ECE Platt | melhor corte (>=30 ev) | eventos | "
             "liquido medio | IC95 inf |",
             "|---|---:|---|---:|---|---:|---:|---:|---:|---:|---:|"]
    for r in out["rows"]:
        if r["status"] != "ok":
            lines.append("| %s | %s | %s | - | %s |" % (
                r["model"], r["horizon_s"], r["role"], r["status"]))
            continue
        b = r["best_platt_cut_min_events"] or {}
        ci = b.get("ci95_mean_net_brl") or [None]
        lines.append(
            "| %s | %ss | %s | %d | %.4f/%.4f | %s | %.3f | %s | %s | "
            "%s | %s |" % (
                r["model"], r["horizon_s"], r["role"],
                r["validation_records"], r["brier_raw"], r["brier_platt"],
                ("%.3f" % r["brier_skill_platt_vs_constant"])
                if r["brier_skill_platt_vs_constant"] is not None else "-",
                r["ece_platt"], b.get("cut", "-"), b.get("events", "-"),
                ("%.2f" % b["mean_net_brl"])
                if b.get("mean_net_brl") is not None else "-",
                ("%.2f" % ci[0]) if ci[0] is not None else "-"))
    lines += ["", "Veredito: **%s** — %s" % (out["verdict"]["status"],
                                             out["verdict"]["detail"]),
              "", "Candidatos mais proximos (Platt, 2 ticks):"]
    for c in out["closest_candidates"]:
        lines.append("- %s %ss (%s) corte %.3f: %d/6 checks, falhou %s; "
                     "%d eventos/%d sessoes, medio %s" % (
                         c["model"], c["horizon_s"], c["role"], c["cut"],
                         c["checks_passed"], c["failed_checks"] or "-",
                         c["events"], c["event_sessions"],
                         ("R$%.2f" % c["mean_net_brl"])
                         if c["mean_net_brl"] is not None else "-"))
    return "\n".join(lines) + "\n"


def _self_test():
    payload = diag._fixture_payload()
    report = diag.diagnose(payload)
    out = analyse(report, payload)
    assert out["multiple_comparisons"]["platt_combinations"] == \
        1 * 5 * len(diag.CUTS)
    assert all(r["role"] == ("native" if r["horizon_s"] == 10 else
                             "transfer_diagnostic_only")
               for r in out["rows"])
    assert out["verdict"]["status"] in (
        "frozen_prospective_only", "no_challenger",
        "freeze_blocked_transfer_horizon")
    if report["challenger"] and \
            report["challenger"]["horizon_s"] == 10:
        assert out["freeze_manifest"]["freeze_manifest_sha256"]
        assert out["freeze_manifest"]["final_calibrator_records"] > 0
        pending = analyse(report)
        assert pending["freeze_manifest"]["status"] == \
            "freeze_pending_final_calibrator"
    # Transferencia nao congela: forca challenger em 60s.
    fake = json.loads(json.dumps(report))
    fake["challenger"] = dict(report["challenger"] or {
        "challenger_id": "challenger-x", "config_sha256": "x",
        "parent_champion_id": "c", "parent_champion_pin": "p",
        "model_id": "observavel", "track": "observable",
        "horizon_s": 60, "cut": 0.6,
        "data_manifest_sha256": "m", "calibrations_by_fold": {}})
    fake["challenger"]["horizon_s"] = 60
    blocked = analyse(fake, payload)
    assert blocked["verdict"]["status"] == \
        "freeze_blocked_transfer_horizon"
    assert blocked["freeze_manifest"] is None
    assert "transferencia" in render_markdown(out)
    print("qf_reconstruction_analysis self-test: 6/6 OK")


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--diagnostic-json")
    ap.add_argument("--payload-json")
    ap.add_argument("--out")
    ap.add_argument("--markdown-out")
    args = ap.parse_args(argv)
    if args.self_test:
        _self_test()
        return 0
    if not args.diagnostic_json:
        ap.error("--diagnostic-json obrigatorio")
    with open(args.diagnostic_json) as fh:
        report = json.load(fh)
    payload = None
    if args.payload_json:
        with open(args.payload_json) as fh:
            payload = json.load(fh)
    out = analyse(report, payload)
    text = json.dumps(out, indent=2, ensure_ascii=False)
    if args.out:
        with open(args.out, "w") as fh:
            fh.write(text + "\n")
    else:
        print(text)
    if args.markdown_out:
        with open(args.markdown_out, "w") as fh:
            fh.write(render_markdown(out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
