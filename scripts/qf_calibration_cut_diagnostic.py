#!/usr/bin/env python3
"""Diagnostico calibracao/cortes/horizontes treino-validacao (Chat 7750712152).

Consome previsoes historicas ja geradas causalmente (sem fit de modelo
aqui) em dobras walk-forward declaradas. Calibracao Platt e ajustada
SOMENTE no treino de cada dobra; corte/horizonte sao examinados e, se
os criterios pre-registrados passarem, selecionados SOMENTE na
validacao historica. Sessões vistas 2026-12-14/15 sao recusadas em
qualquer papel: nao calibram, nao selecionam e nao viram holdout.

Semantica por trilha, nunca fundida:
- observable: p = P(preco sobe); direcao = sinal(p-0.5),
  confianca = max(p, 1-p); y_h = subiu no horizonte h.
- qf008: p = P(lado candidato correto); direcao = lado candidato,
  confianca = p; y_h = lado candidato correto em h. p baixo nunca
  vira entrada contraria.

Horizontes pre-registrados 10/30/60/120/300s. Economia e markout
VWAP (nao fill): liquido = lado*(exit-entry)*valor_ponto - custo
ida/volta - slippage_ticks_total*valor_tick, sem sobrepor posicoes
[k+11, k+11+h) por sessao/modelo/horizonte. Baselines: flat (R$0,
ausencia de eventos nao e ganho), todos os candidatos na direcao do
modelo e probabilidade constante da prevalencia do treino.
Incerteza: bootstrap deterministico agrupado por sessao de validacao.

Challenger versionado so nasce se TODOS os criterios passarem na
validacao (eventos, sessoes, Brier skill, ECE, liquido medio e limite
inferior do IC agrupado > 0 no cenario principal). Campeao intacto,
sem promocao, sem ordens; comparacao so prospectiva em sessao nova.

Entrada JSON:
{"asset":"WDO","champion_id":"...","champion_pin":"...",
 "data_manifest_sha256":"...",
 "folds":[{"fold_id":"f1","train_dates":[...],"embargo_dates":[...],
           "validation_dates":[...],
           "model_training_dates":[...]}],
 "records":[{"fold_id":"f1","split":"train|validation",
   "session_date":"2026-12-04","model_id":"observavel",
   "track":"observable|qf008","k":33300,"candidate_side":1,"p":0.61,
   "outcomes":{"10":{"y":1,"entry_vwap":5640.0,"exit_vwap":5641.0},
               "30":{...},"60":{...},"120":{...},"300":{...}}}]}
candidate_side obrigatorio em qf008; em observable e ignorado.
Outcome ausente = cobertura faltante contada, nunca imputada.
"""
import argparse, hashlib, json, math, random, sys
from datetime import date

VERSION = "qf-calibration-cut-diagnostic-v1"
SEEN_SESSIONS = {"2026-12-14", "2026-12-15"}
HORIZONS_S = (10, 30, 60, 120, 300)
CUTS = (0.50, 0.525, 0.55, 0.575, 0.60, 0.625, 0.65, 0.675,
        0.70, 0.725, 0.75)
ECONOMICS = {"WDO": {"point_brl": 10.0, "tick_brl": 5.0, "fee_brl": 2.40},
             "WIN": {"point_brl": 0.20, "tick_brl": 1.0, "fee_brl": 1.00}}
SLIPPAGE_TICKS_TOTAL = (0, 1, 2)
MAIN_SLIPPAGE_TICKS = 2  # operacional: 1 tick por perna (Chat 7750852691); cenarios 0/1/2 reportados
# Criterios pre-registrados do challenger (validacao historica).
MIN_EVENTS = 30
MIN_EVENT_SESSIONS = 3
MAX_ECE = 0.05
BOOTSTRAP_REPS = 2000
BOOTSTRAP_SEED = 42


def _canon(x):
    return json.dumps(x, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False).encode()


def _sha(x):
    return hashlib.sha256(_canon(x)).hexdigest()


def _finite(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool) \
        and math.isfinite(x)


def _quantile(sorted_vals, q):
    if not sorted_vals:
        return None
    if len(sorted_vals) == 1:
        return sorted_vals[0]
    pos = q * (len(sorted_vals) - 1)
    lo, hi = int(math.floor(pos)), int(math.ceil(pos))
    if lo == hi:
        return sorted_vals[lo]
    return sorted_vals[lo] + (sorted_vals[hi] - sorted_vals[lo]) * (pos - lo)


def distribution(vals):
    vals = sorted(vals)
    if not vals:
        return {"n": 0}
    return {"n": len(vals), "min": vals[0], "max": vals[-1],
            "mean": sum(vals) / len(vals),
            "q05": _quantile(vals, 0.05), "q25": _quantile(vals, 0.25),
            "median": _quantile(vals, 0.5), "q75": _quantile(vals, 0.75),
            "q95": _quantile(vals, 0.95), "q99": _quantile(vals, 0.99)}


def calibration_metrics(y, p, *, baseline_rate=None, n_bins=10):
    if not y or len(y) != len(p):
        raise ValueError("y_p_ausentes_ou_desalinhados")
    n = len(y)
    eps = 1e-15
    brier = sum((pi - yi) ** 2 for yi, pi in zip(y, p)) / n
    logloss = -sum(yi * math.log(max(pi, eps)) +
                   (1 - yi) * math.log(max(1 - pi, eps))
                   for yi, pi in zip(y, p)) / n
    bins, ece, mce = [], 0.0, 0.0
    for b in range(n_bins):
        lo, hi = b / n_bins, (b + 1) / n_bins
        idx = [i for i, pi in enumerate(p)
               if lo <= pi < hi or (b == n_bins - 1 and pi == 1.0)]
        if not idx:
            bins.append({"bin": [lo, hi], "n": 0,
                         "mean_predicted": None,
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
    out = {"n": n, "positive_rate": sum(y) / n, "brier": brier,
           "log_loss": logloss, "ece": ece, "mce": mce,
           "reliability_bins": bins}
    if baseline_rate is not None:
        if not 0.0 < baseline_rate < 1.0:
            raise ValueError("baseline_rate_fora_de_0_1")
        base = calibration_metrics(y, [baseline_rate] * n, n_bins=n_bins)
        out["baseline_constant"] = {
            "rate": baseline_rate, "brier": base["brier"],
            "log_loss": base["log_loss"],
            "brier_skill_vs_baseline":
                1 - brier / base["brier"] if base["brier"] else None,
            "log_loss_delta_vs_baseline": logloss - base["log_loss"]}
    return out


def fit_platt(y, p):
    """Platt 1D (Newton, regularizacao fraca) so no treino."""
    if len(y) < 20 or len(set(y)) != 2:
        return None
    xs = [math.log(min(max(pi, 1e-9), 1 - 1e-9) /
                   (1 - min(max(pi, 1e-9), 1 - 1e-9))) for pi in p]
    a, b, lam = 1.0, 0.0, 1e-3
    for _ in range(100):
        ga = gb = haa = hab = hbb = 0.0
        for xi, yi in zip(xs, y):
            z = a * xi + b
            q = 1 / (1 + math.exp(-z)) if z >= 0 else \
                math.exp(z) / (1 + math.exp(z))
            d = q - yi
            ga += d * xi; gb += d
            w = max(q * (1 - q), 1e-12)
            haa += w * xi * xi; hab += w * xi; hbb += w
        ga += lam * (a - 1.0); gb += lam * b
        haa += lam; hbb += lam
        det = haa * hbb - hab * hab
        if abs(det) < 1e-18:
            break
        da = (hbb * ga - hab * gb) / det
        db = (haa * gb - hab * ga) / det
        a -= da; b -= db
        if abs(da) + abs(db) < 1e-12:
            break
    return {"method": "platt_logit", "a": a, "b": b,
            "fit_scope": "train_only", "n_train": len(y)}


def apply_platt(cal, p):
    if cal is None:
        return p
    pc = min(max(p, 1e-9), 1 - 1e-9)
    z = cal["a"] * math.log(pc / (1 - pc)) + cal["b"]
    return 1 / (1 + math.exp(-z)) if z >= 0 else \
        math.exp(z) / (1 + math.exp(z))


def _direction_confidence(track, p, candidate_side):
    if track == "observable":
        return (1 if p >= 0.5 else -1), max(p, 1 - p)
    return candidate_side, p


def _validate(payload):
    if not isinstance(payload, dict):
        raise ValueError("payload_invalido")
    asset = payload.get("asset")
    if asset not in ECONOMICS:
        raise ValueError("asset_WIN_ou_WDO")
    for field in ("champion_id", "champion_pin", "data_manifest_sha256"):
        if not str(payload.get(field, "")).strip():
            raise ValueError("campo_obrigatorio:" + field)
    folds = payload.get("folds")
    records = payload.get("records")
    if not folds or not records:
        raise ValueError("folds_e_records_obrigatorios")
    fold_by_id = {}
    for f in folds:
        fid = f.get("fold_id")
        if not fid or fid in fold_by_id:
            raise ValueError("fold_id_ausente_ou_duplicado")
        for role in ("train_dates", "validation_dates"):
            ds = f.get(role)
            if not ds or len(set(ds)) != len(ds) or ds != sorted(ds):
                raise ValueError("datas_invalidas:" + role)
            for d in ds:
                date.fromisoformat(d)
                if d in SEEN_SESSIONS:
                    raise ValueError("sessao_vista_recusada:" + d)
        embargo = f.get("embargo_dates") or []
        for d in embargo:
            date.fromisoformat(d)
            if d in SEEN_SESSIONS:
                raise ValueError("sessao_vista_recusada:" + d)
        if set(f["train_dates"]) & set(f["validation_dates"]):
            raise ValueError("treino_validacao_sobrepostos")
        if max(f["train_dates"]) >= min(f["validation_dates"]):
            raise ValueError("validacao_deve_ser_posterior_ao_treino")
        if embargo and not (max(f["train_dates"]) < min(embargo)
                            and max(embargo) < min(f["validation_dates"])):
            raise ValueError("embargo_fora_da_janela")
        model_dates = f.get("model_training_dates") or []
        for d in model_dates:
            date.fromisoformat(d)
            if d in SEEN_SESSIONS:
                raise ValueError("sessao_vista_recusada:" + d)
        if model_dates and max(model_dates) >= min(f["validation_dates"]):
            raise ValueError("modelo_treinado_na_validacao_ou_depois")
        fold_by_id[fid] = f
    seen_keys = set()
    for r in records:
        f = fold_by_id.get(r.get("fold_id"))
        if f is None:
            raise ValueError("record_fold_desconhecido")
        split = r.get("split")
        if split not in ("train", "validation"):
            raise ValueError("split_invalido")
        d = r.get("session_date")
        date.fromisoformat(d)
        if d in SEEN_SESSIONS:
            raise ValueError("sessao_vista_recusada:" + d)
        allowed = f["train_dates"] if split == "train" \
            else f["validation_dates"]
        if d not in allowed:
            raise ValueError("record_fora_das_datas_da_dobra")
        if r.get("track") not in ("observable", "qf008"):
            raise ValueError("track_invalida")
        if not str(r.get("model_id", "")).strip():
            raise ValueError("model_id_obrigatorio")
        if type(r.get("k")) is not int or r["k"] < 0:
            raise ValueError("k_invalido")
        if not _finite(r.get("p")) or not 0.0 <= r["p"] <= 1.0:
            raise ValueError("p_invalida")
        if r["track"] == "qf008" and r.get("candidate_side") not in (1, -1):
            raise ValueError("candidate_side_obrigatorio_qf008")
        key = (r["fold_id"], split, d, r["model_id"], r["track"], r["k"])
        if key in seen_keys:
            raise ValueError("record_duplicado")
        seen_keys.add(key)
        outcomes = r.get("outcomes") or {}
        if not isinstance(outcomes, dict):
            raise ValueError("outcomes_invalidos")
        for h, oc in outcomes.items():
            if int(h) not in HORIZONS_S:
                raise ValueError("horizonte_nao_pre_registrado:" + str(h))
            if oc.get("y") not in (0, 1) \
                    or not _finite(oc.get("entry_vwap")) \
                    or not _finite(oc.get("exit_vwap")):
                raise ValueError("outcome_invalido")
    return fold_by_id


def _economics(events, asset, slippage_ticks):
    """events ordenados [(session,k,horizon,net_gross_brl)] sem sobrepor."""
    e = ECONOMICS[asset]
    curve = peak = max_dd = 0.0
    nets, skipped, busy = [], 0, {}
    by_session = {}
    for session, k, horizon, gross in sorted(events):
        start, end = k + 11, k + 11 + horizon
        if start < busy.get(session, -1):
            skipped += 1
            continue
        busy[session] = end
        net = gross - e["fee_brl"] - slippage_ticks * e["tick_brl"]
        nets.append(net)
        by_session.setdefault(session, []).append(net)
        curve += net
        peak = max(peak, curve)
        max_dd = max(max_dd, peak - curve)
    gross_total = sum(n + e["fee_brl"] + slippage_ticks * e["tick_brl"]
                      for n in nets)
    wins = sum(n for n in nets if n > 0)
    losses = -sum(n for n in nets if n < 0)
    return {"events": len(nets), "skipped_overlap": skipped,
            "event_sessions": len(by_session),
            "gross_brl": gross_total, "net_brl": curve,
            "mean_net_brl": curve / len(nets) if nets else None,
            "max_drawdown_brl": max_dd,
            "profit_factor": wins / losses if losses > 0 else None,
            "fee_brl_round_trip": e["fee_brl"],
            "slippage_ticks_total": slippage_ticks,
            "net_vs_flat_brl": curve,
            "_by_session": by_session}


def _cluster_bootstrap_mean(by_session):
    sessions = sorted(by_session)
    if len(sessions) < 2:
        return {"sessions": len(sessions), "ci95_mean_net_brl": None,
                "note": "sessoes_insuficientes_para_bootstrap_agrupado"}
    rng = random.Random(BOOTSTRAP_SEED)
    means = []
    for _ in range(BOOTSTRAP_REPS):
        nets = []
        for _ in sessions:
            nets += by_session[rng.choice(sessions)]
        if nets:
            means.append(sum(nets) / len(nets))
    means.sort()
    return {"sessions": len(sessions), "reps": BOOTSTRAP_REPS,
            "seed": BOOTSTRAP_SEED,
            "ci95_mean_net_brl": [_quantile(means, 0.025),
                                  _quantile(means, 0.975)]}


def diagnose(payload):
    fold_by_id = _validate(payload)
    asset = payload["asset"]
    e = ECONOMICS[asset]
    groups = {}
    for r in payload["records"]:
        groups.setdefault((r["model_id"], r["track"]), []).append(r)
    models = {}
    challenger_candidates = []
    for (model_id, track), recs in sorted(groups.items()):
        horizons = {}
        for horizon in HORIZONS_S:
            # Calibracao por dobra: Platt no treino, avalia validacao.
            val_y, val_p_raw, val_p_cal, val_recs = [], [], [], []
            train_rates, calibrations, missing = [], {}, 0
            for fid, fold in sorted(fold_by_id.items()):
                train = [r for r in recs if r["fold_id"] == fid
                         and r["split"] == "train"
                         and str(horizon) in (r.get("outcomes") or {})]
                val = [r for r in recs if r["fold_id"] == fid
                       and r["split"] == "validation"]
                missing += sum(1 for r in val
                               if str(horizon) not in (r.get("outcomes") or {}))
                val = [r for r in val
                       if str(horizon) in (r.get("outcomes") or {})]
                if not train or not val:
                    continue
                # p calibrado preserva semantica: observable calibra
                # P(sobe); qf008 calibra P(candidato correto).
                cal = fit_platt([r["outcomes"][str(horizon)]["y"]
                                 for r in train],
                                [r["p"] for r in train])
                calibrations[fid] = cal
                train_rates.append(
                    sum(r["outcomes"][str(horizon)]["y"] for r in train)
                    / len(train))
                for r in val:
                    val_y.append(r["outcomes"][str(horizon)]["y"])
                    val_p_raw.append(r["p"])
                    val_p_cal.append(apply_platt(cal, r["p"]))
                    val_recs.append(r)
            if not val_recs:
                horizons[str(horizon)] = {
                    "status": "sem_validacao_com_outcome",
                    "missing_outcomes_validation": missing}
                continue
            baseline_rate = sum(train_rates) / len(train_rates)
            raw_cal = calibration_metrics(val_y, val_p_raw,
                                          baseline_rate=baseline_rate)
            cal_cal = calibration_metrics(val_y, val_p_cal,
                                          baseline_rate=baseline_rate)
            conf_raw = [_direction_confidence(track, p, r.get("candidate_side"))[1]
                        for p, r in zip(val_p_raw, val_recs)]
            conf_cal = [_direction_confidence(track, p, r.get("candidate_side"))[1]
                        for p, r in zip(val_p_cal, val_recs)]
            cuts = []
            for cut in CUTS:
                for label, probs in (("raw", val_p_raw),
                                     ("platt", val_p_cal)):
                    events, accepted = [], 0
                    for p, r in zip(probs, val_recs):
                        side, conf = _direction_confidence(
                            track, p, r.get("candidate_side"))
                        if conf < cut:
                            continue
                        accepted += 1
                        oc = r["outcomes"][str(horizon)]
                        gross = side * (oc["exit_vwap"] - oc["entry_vwap"]) \
                            * e["point_brl"]
                        events.append((r["session_date"], r["k"],
                                       horizon, gross))
                    scenarios = {}
                    for slip in SLIPPAGE_TICKS_TOTAL:
                        econ = _economics(events, asset, slip)
                        by_session = econ.pop("_by_session")
                        if slip == MAIN_SLIPPAGE_TICKS:
                            econ["uncertainty"] = \
                                _cluster_bootstrap_mean(by_session)
                        scenarios[str(slip)] = econ
                    main = scenarios[str(MAIN_SLIPPAGE_TICKS)]
                    cuts.append({
                        "cut": cut, "probability": label,
                        "accepted_before_overlap": accepted,
                        "coverage": accepted / len(val_recs),
                        "abstentions": len(val_recs) - accepted,
                        "scenarios_slippage_ticks_total": scenarios})
                    # Criterios do challenger: so probabilidade
                    # calibrada no treino, cenario principal.
                    if label == "platt":
                        ci = main["uncertainty"]["ci95_mean_net_brl"]
                        checks = {
                            "min_events": main["events"] >= MIN_EVENTS,
                            "min_event_sessions":
                                main["event_sessions"] >= MIN_EVENT_SESSIONS,
                            "brier_skill_positive":
                                (cal_cal["baseline_constant"]
                                 ["brier_skill_vs_baseline"] or 0) > 0,
                            "ece_within_limit": cal_cal["ece"] <= MAX_ECE,
                            "mean_net_positive":
                                (main["mean_net_brl"] or 0) > 0,
                            "ci95_lower_positive":
                                bool(ci) and ci[0] > 0}
                        if all(checks.values()):
                            challenger_candidates.append({
                                "model_id": model_id, "track": track,
                                "horizon_s": horizon, "cut": cut,
                                "checks": checks,
                                "mean_net_brl": main["mean_net_brl"],
                                "events": main["events"],
                                "calibrations_by_fold": calibrations})
            # Baseline todos-candidatos (corte 0.50 cru) ja esta em cuts;
            # referencia explicita para leitura.
            horizons[str(horizon)] = {
                "status": "ok",
                "validation_records": len(val_recs),
                "missing_outcomes_validation": missing,
                "validation_sessions": sorted({r["session_date"]
                                               for r in val_recs}),
                "p_distribution_validation": distribution(val_p_raw),
                "confidence_distribution_raw": distribution(conf_raw),
                "confidence_distribution_platt": distribution(conf_cal),
                "calibration_raw": raw_cal,
                "calibration_platt_train_only": cal_cal,
                "calibrations_by_fold": calibrations,
                "cuts": cuts,
                "baseline_flat_net_brl": 0.0,
                "note": "validacao historica e conjunto de selecao; "
                        "nao e holdout intocado"}
        models[model_id + "|" + track] = {
            "model_id": model_id, "track": track,
            "records": len(recs),
            "train_sessions": sorted({r["session_date"] for r in recs
                                      if r["split"] == "train"}),
            "validation_sessions": sorted({r["session_date"] for r in recs
                                           if r["split"] == "validation"}),
            "horizons": horizons}
    challenger = None
    if challenger_candidates:
        # Pre-registrado: maior limite inferior nao esta guardado;
        # desempate deterministico por eventos e depois mean_net,
        # sem olhar sessao nova.
        best = sorted(challenger_candidates,
                      key=lambda c: (-c["events"], -c["mean_net_brl"],
                                     c["horizon_s"], c["cut"]))[0]
        config = {"parent_champion_id": payload["champion_id"],
                  "parent_champion_pin": payload["champion_pin"],
                  "model_id": best["model_id"], "track": best["track"],
                  "horizon_s": best["horizon_s"], "cut": best["cut"],
                  "probability": "platt_train_only",
                  "calibrations_by_fold": best["calibrations_by_fold"],
                  "data_manifest_sha256": payload["data_manifest_sha256"],
                  "selection_scope": "historical_train_validation_only",
                  "seen_sessions_excluded": sorted(SEEN_SESSIONS)}
        challenger = dict(config)
        challenger.update({
            "challenger_id": "challenger-" + _sha(config)[:16],
            "config_sha256": _sha(config),
            "status": "challenger_versioned_prospective_only",
            "checks": best["checks"], "events_validation": best["events"],
            "mean_net_brl_validation": best["mean_net_brl"],
            "promotion_approved": False, "order_permission": False,
            "next_step": "comparar congelado ao lado do campeao em "
                         "sessao nova intocada; sem baixar corte do campeao"})
    inventory = {
        "folds": [{k: f.get(k) for k in
                   ("fold_id", "train_dates", "embargo_dates",
                    "validation_dates", "model_training_dates")}
                  for f in payload["folds"]],
        "records": len(payload["records"]),
        "sessions": sorted({r["session_date"] for r in payload["records"]}),
        "seen_sessions_present": sorted(
            {r["session_date"] for r in payload["records"]} & SEEN_SESSIONS)}
    return {"version": VERSION, "asset": asset,
            "champion_id": payload["champion_id"],
            "champion_pin": payload["champion_pin"],
            "champion_unchanged": True,
            "data_manifest_sha256": payload["data_manifest_sha256"],
            "input_sha256": _sha(payload),
            "scope": "historical_train_validation_only",
            "seen_sessions_excluded": sorted(SEEN_SESSIONS),
            "horizons_s": list(HORIZONS_S), "cuts": list(CUTS),
            "economics": e, "main_slippage_ticks_total": MAIN_SLIPPAGE_TICKS,
            "challenger_criteria": {
                "min_events": MIN_EVENTS,
                "min_event_sessions": MIN_EVENT_SESSIONS,
                "max_ece": MAX_ECE,
                "brier_skill_vs_constant_baseline": ">0",
                "mean_net_and_ci95_lower": ">0 no cenario principal"},
            "inventory": inventory, "models": models,
            "challenger": challenger,
            "challenger_blocker": None if challenger else
                "nenhum corte/horizonte calibrado passou em todos os "
                "criterios pre-registrados na validacao historica",
            "promotion_approved": False, "order_permission": False,
            "orders_sent": 0,
            "note": "markout VWAP, nao fill; R$0 sem eventos nao e ganho; "
                    "WIN nao usa modelo WDO"}


def _fixture_payload():
    records = []
    train_dates = ["2026-11-24", "2026-11-25", "2026-11-26",
                   "2026-11-27", "2026-11-28"]
    val_dates = ["2026-12-04", "2026-12-07", "2026-12-08"]
    for split, dates in (("train", train_dates),
                         ("validation", val_dates)):
        for d in dates:
            for i in range(60):
                up = 1 if i % 5 in (0, 1, 2) else 0
                p = 0.72 if up else 0.34
                outcomes = {}
                for h in HORIZONS_S:
                    move = 2.0 if up else -2.0  # fixture: sobrevive ao cenario principal 2 ticks
                    outcomes[str(h)] = {
                        "y": up, "entry_vwap": 5640.0,
                        "exit_vwap": 5640.0 + move}
                records.append({
                    "fold_id": "f1", "split": split, "session_date": d,
                    "model_id": "observavel", "track": "observable",
                    "k": 33300 + i * 400, "p": p, "outcomes": outcomes})
    return {"asset": "WDO", "champion_id": "obs-v1",
            "champion_pin": "pin-obs", "data_manifest_sha256": "d" * 64,
            "folds": [{"fold_id": "f1", "train_dates": train_dates,
                       "embargo_dates": [],
                       "validation_dates": val_dates,
                       "model_training_dates": train_dates[:3]}],
            "records": records}


def _self_test():
    checks = []
    def check(c, label):
        checks.append(label); assert c, label
    rep = diagnose(_fixture_payload())
    check(rep["seen_sessions_excluded"] == ["2026-12-14", "2026-12-15"]
          and rep["inventory"]["seen_sessions_present"] == [],
          "sem_14_15")
    h10 = rep["models"]["observavel|observable"]["horizons"]["10"]
    check(h10["validation_records"] == 180
          and h10["calibration_platt_train_only"]["n"] == 180,
          "calibracao_validacao")
    check(set(rep["models"]["observavel|observable"]["horizons"])
          == {str(h) for h in HORIZONS_S}, "horizons_pre_registrados")
    check(rep["challenger"] is not None
          and rep["challenger"]["promotion_approved"] is False
          and rep["champion_unchanged"] is True,
          "challenger_versionado_sem_promocao")
    bad = _fixture_payload()
    bad["records"][0]["session_date"] = "2026-12-14"
    try:
        diagnose(bad); check(False, "sessao_vista_recusada")
    except ValueError:
        check(True, "sessao_vista_recusada")
    # qf008: p baixo nao inverte; sem eventos no corte alto.
    side, conf = _direction_confidence("qf008", 0.30, -1)
    check(side == -1 and conf == 0.30, "qf008_sem_inversao")
    econ = _economics([("2026-12-11", 33300, 300, 50.0),
                       ("2026-12-11", 33310, 300, 50.0)],
                      "WDO", 1)
    check(econ["events"] == 1 and econ["skipped_overlap"] == 1
          and abs(econ["net_brl"] - (50 - 2.40 - 5.0)) < 1e-9,
          "sem_sobreposicao_custo_slippage")
    src = open(__file__).read()
    check(("order_" + "send(") not in src, "sem_superficie_ordem")
    print("qf_calibration_cut_diagnostic self-test: %d/%d OK"
          % (len(checks), len(checks)))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--input")
    ap.add_argument("--out")
    args = ap.parse_args(argv)
    if args.self_test:
        return _self_test()
    if not args.input:
        ap.error("--input obrigatorio (ou --self-test)")
    with open(args.input) as fh:
        payload = json.load(fh)
    report = diagnose(payload)
    text = json.dumps(report, ensure_ascii=False, indent=2)
    if args.out:
        with open(args.out, "w") as fh:
            fh.write(text + "\n")
    else:
        print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
