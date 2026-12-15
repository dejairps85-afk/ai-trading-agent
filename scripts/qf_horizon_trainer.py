#!/usr/bin/env python3
"""Treinador por horizonte + pipeline diario (Chat 7752141038/7752188754).

Consome DIRETAMENTE o cache qf008_profit_event_cache_v1 (JSONL por
evento: asset/session_date/k/candidate_side/features/outcomes), sem
nova extracao. Cada horizonte 10/30/60/120/300s tem ROTULO PROPRIO:
- classificacao: y_h = lado candidato correto em h (empate = 0,
  explicito; missing = fora, contado, nunca imputado);
- regressao: retorno liquido markout do lado candidato em h
  (lado*(exit-entry)*ponto - taxa - slippage principal), sem
  confundir probabilidade com retorno.
Modelos: RF original (100/depth4/leaf30/seed42) como referencia e
baselines simples (constante de prevalencia/media do treino,
persistencia = sinal do delta de fluxo da feature base, logistica/
ridge simples quando sklearn presente). Splits cronologicos
expansivos com embargo de 1 sessao + purga por horizonte (treino so
com sessoes cujo desfecho nao invade a validacao: sessao inteira e a
unidade, embargo >= 1 sessao cobre o horizonte maximo intradiario).
Sessoes vistas 14-15/12 recusadas; 01-04/08-11 ja foram selecao --
validacao historica NAO e holdout novo. Criterios fixados ANTES:
challenger so se >=30 eventos, >=3 sessoes, skill>0 vs constante,
liquido medio e IC95 agrupado >0 no cenario principal 2 ticks
totais (0/1 sensibilidades), sem sobreposicao [k+11,k+11+h).
Combinacoes contadas (bracos x horizontes x tarefas x cortes) com
aviso de vies de selecao. Sem promocao, sem ordens.

Pipeline diario incremental (7752188754): journal append-only
hash-chain de experiencias (previsao/abstencao ANTES do label,
contexto causal, versao/hash, fonte Profit/MT5 separada, WIN/WDO
separados), maturacao de labels so apos desfecho, dedupe por
sessao/ativo/bin/modelo/fonte, re-fit cronologico por lote diario
(RF sem partial_fit; janela expansiva vs rolante = hipotese
pre-registrada), challenger SGD incremental opcional em shadow,
drift de features/prevalencia, relatorio diario manter/rejeitar.
Nao reajusta modelo ativo a cada erro; promocao so prospectiva.

v3 (Chat 7752397294): gatilho ANTES do fit (sem novos labels
maduros compativeis desde o checkpoint = zero fits), dataset por
fonte/ativo/contrato/schema/arm/horizonte deduplicado por
evento/label incorporado ao cache cumulativo, checkpoint
last_refit_seq atomico so apos sucesso, estimador real persistido
com pin de bytes e predict identico apos recarregar; previsoes
tardias/precoces registradas e rotuladas inelegiveis (elegivel:
fechamento causal k+10 <= t <= k+11).

v4 (Chat 7752930826): merge indexado por contrato/sessao/k (sem
colisao de vencimentos), contrato do cache inequivoco via evento
ou manifesto, conflitos lado/outcome/features contados e fora do
fit, gatilho conta so exemplos realmente incorporados (duplicata
do cache nao conta), checkpoint com pin proprio + verificacao do
prefixo do journal e do pin do cache, escrita atomica compativel
com Windows (fsync de diretorio best-effort, falha apos replace
nao torna o ciclo ambiguo). Dataset MT5 proprio
(qf_mt5_event_cache_v1, observavel 21 + 4 bracos) separado do
Profit; adaptador do journal shadow em qf_mt5_journal_adapter.py."""
import argparse, hashlib, json, math, os, pickle, random, sys, tempfile
from datetime import date

VERSION = "qf-horizon-trainer-v6"
CACHE_SCHEMA = "qf008_profit_event_cache_v1"
MT5_CACHE_SCHEMA = "qf_mt5_event_cache_v1"
CACHE_SCHEMAS = {CACHE_SCHEMA: "Profit", MT5_CACHE_SCHEMA: "MT5"}
SEEN = {"2026-12-14", "2026-12-15"}
SEEN_MANIFEST = {
    "2026-12-01": "selection", "2026-12-02": "selection",
    "2026-12-03": "selection", "2026-12-04": "selection",
    "2026-12-08": "selection", "2026-12-09": "selection",
    "2026-12-10": "selection", "2026-12-11": "selection",
    "2026-12-14": "seen_holdout", "2026-12-15": "seen_holdout"}
HORIZONS = (10, 30, 60, 120, 300)
ARMS = ("mini_original", "paired_original", "mini_extended",
        "paired_extended")
MT5_ARMS = ("observable",) + ARMS
ARM_DIMS = {"observable": 21, "mini_original": 4, "paired_original": 7,
            "mini_extended": 14, "paired_extended": 27}
CUTS = (0.50, 0.55, 0.60, 0.65, 0.70, 0.75)
REG_THRESHOLDS_BRL = (0.0, 2.5, 5.0, 10.0)  # retorno liquido previsto >
ECON = {"WDO": {"point": 10.0, "tick": 5.0, "fee": 2.40},
        "WIN": {"point": 0.20, "tick": 1.0, "fee": 1.00}}
MAIN_SLIP = 2
MIN_EVENTS, MIN_SESSIONS = 30, 3
RF_PARAMS = {"n_estimators": 100, "max_depth": 4,
             "min_samples_leaf": 30, "random_state": 42, "n_jobs": 2}


def _canon(x):
    return json.dumps(x, sort_keys=True, separators=(",", ":")).encode()


def _sha_bytes(b):
    return hashlib.sha256(b).hexdigest()


def _finite(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool) \
        and math.isfinite(x)


# ------------------------------------------------------------- cache
def _event_contract(ev, contract=None, contracts_by_session=None):
    """Contrato inequivoco do evento: campo do evento, manifesto
    por sessao ou contrato unico declarado; senao None (ambiguo)."""
    if ev.get("contract"):
        return ev["contract"]
    if contracts_by_session and contracts_by_session.get(
            ev.get("session_date")):
        return contracts_by_session[ev["session_date"]]
    return contract


def load_cache(path, expected_sha256=None, manifest_path=None,
               contract=None, contracts_by_session=None,
               schema=CACHE_SCHEMA):
    """Cache Profit (qf008) ou MT5 proprio (qf_mt5_event_cache_v1).

    Contrato inequivoco (Chat 7752930826): por evento, por manifesto
    (contract/contract_by_session + sha256 do cache conferido) ou
    declarado; cache sem contrato resolvivel carrega para fit
    estatico, mas merge de experiencias e recusado/contado.
    """
    if schema not in CACHE_SCHEMAS:
        raise ValueError("cache_schema_nao_suportado:" + str(schema))
    raw = open(path, "rb").read()
    digest = _sha_bytes(raw)
    if expected_sha256 and digest != expected_sha256:
        raise ValueError("cache_pin_divergente")
    manifest = None
    if manifest_path:
        manifest = json.load(open(manifest_path))
        if manifest.get("schema") not in (schema, None):
            raise ValueError("cache_manifesto_schema_divergente")
        if manifest.get("cache_sha256") not in (None, digest):
            raise ValueError("cache_manifesto_pin_divergente")
        contract = contract or manifest.get("contract")
        contracts_by_session = contracts_by_session or \
            manifest.get("contract_by_session")
    events = []
    for i, line in enumerate(raw.decode().splitlines()):
        if not line.strip():
            continue
        ev = json.loads(line)
        for f in ("asset", "session_date", "k", "features", "outcomes"):
            if f not in ev:
                raise ValueError(f"cache_campo_ausente:{f}:linha{i}")
        if ev["session_date"] in SEEN:
            raise ValueError(f"sessao_vista_no_cache:{ev['session_date']}")
        if schema == CACHE_SCHEMA:
            if ev.get("candidate_side") not in (1, -1):
                raise ValueError("candidate_side_invalido")
            for arm in ARMS:
                v = ev["features"].get(arm)
                if not isinstance(v, list) or len(v) != ARM_DIMS[arm] \
                        or not all(_finite(x) for x in v):
                    raise ValueError(f"features_invalidas:{arm}:linha{i}")
        else:  # MT5: bracos parciais, contrato obrigatorio por evento
            if ev.get("candidate_side") not in (1, -1, None):
                raise ValueError("candidate_side_invalido")
            if not ev.get("contract"):
                raise ValueError(f"cache_mt5_sem_contrato:linha{i}")
            if ev.get("source") not in (None, "MT5"):
                raise ValueError("cache_mt5_fonte_divergente")
            present = [a for a in MT5_ARMS if a in ev["features"]]
            if not present:
                raise ValueError(f"cache_mt5_sem_braco:linha{i}")
            for arm in present:
                v = ev["features"][arm]
                if not isinstance(v, list) or len(v) != ARM_DIMS[arm] \
                        or not all(_finite(x) for x in v):
                    raise ValueError(f"features_invalidas:{arm}:linha{i}")
        for h, oc in ev["outcomes"].items():
            for f in ("entry_vwap", "exit_vwap",
                      "obs_entry_vwap", "obs_exit_vwap"):
                if f in oc and not (_finite(oc[f]) and oc[f] > 0):
                    raise ValueError(f"outcome_precos_invalidos:linha{i}")
        ev_contract = _event_contract(ev, contract,
                                      contracts_by_session)
        if ev_contract:
            ev["contract"] = ev_contract
        events.append(ev)
    if not events:
        raise ValueError("cache_vazio")
    assets = {e["asset"] for e in events}
    if len(assets) != 1:
        raise ValueError("cache_mistura_ativos_separar_WIN_WDO")
    asset = assets.pop()
    if manifest and manifest.get("asset") not in (None, asset):
        raise ValueError("cache_manifesto_asset_divergente")
    sessions = sorted({e["session_date"] for e in events})
    contract_by_session = {}
    for e in events:
        c = e.get("contract")
        if c:
            if contract_by_session.get(e["session_date"], c) != c:
                contract_by_session[e["session_date"]] = None
            else:
                contract_by_session[e["session_date"]] = c
    coverage = {str(h): sum(1 for e in events
                             if str(h) in e["outcomes"])
                for h in HORIZONS}
    return {"events": events, "sha256": digest, "asset": asset,
            "sessions": sessions, "coverage": coverage,
            "schema": schema, "source": CACHE_SCHEMAS[schema],
            "contract": contract,
            "contract_by_session": contract_by_session,
            "contracts": sorted({e["contract"] for e in events
                                 if e.get("contract")}),
            "contract_unambiguous": all(
                e.get("contract") for e in events),
            "manifest": manifest}


def _outcome_prices(ev, h, arm=None):
    """Precos do alvo: observavel usa VWAP de todos os negocios
    (obs_*), bracos QF008 usam VWAP com lado (entry/exit)."""
    oc = ev["outcomes"].get(str(h))
    if oc is None:
        return None
    if arm == "observable":
        entry = oc.get("obs_entry_vwap", oc.get("entry_vwap"))
        exit_ = oc.get("obs_exit_vwap", oc.get("exit_vwap"))
    else:
        entry, exit_ = oc.get("entry_vwap"), oc.get("exit_vwap")
    if not (_finite(entry) and _finite(exit_)
            and entry > 0 and exit_ > 0):
        return None
    return entry, exit_


def net_markout(ev, h, slip_ticks=MAIN_SLIP, arm=None, direction=None):
    """Markout liquido (nao fill). QF008: direcao = lado candidato.
    Observavel: direction +1 long / -1 short explicita."""
    prices = _outcome_prices(ev, h, arm)
    if prices is None:
        return None
    if direction is None:
        direction = 1 if arm == "observable" else ev.get("candidate_side")
    if direction not in (1, -1):
        raise ValueError("candidate_side_invalido")
    e = ECON[ev["asset"]]
    return direction * (prices[1] - prices[0]) * e["point"] \
        - e["fee"] - slip_ticks * e["tick"]


def signed_move_brl(ev, h, arm=None):
    prices = _outcome_prices(ev, h, arm)
    if prices is None:
        return None
    return (prices[1] - prices[0]) * ECON[ev["asset"]]["point"]


def outcome_y(ev, h, arm=None):
    """QF008: lado candidato correto. Observavel: preco subiu.
    Empate = 0 explicito nos dois alvos."""
    prices = _outcome_prices(ev, h, arm)
    if prices is None:
        return None
    oc = ev["outcomes"][str(h)]
    if arm != "observable" and "y" in oc:
        return int(oc["y"])
    if arm == "observable":
        return int(prices[1] > prices[0])
    if ev.get("candidate_side") not in (1, -1):
        return None
    return int(ev["candidate_side"] * (prices[1] - prices[0]) > 0)


# ------------------------------------------------------------- splits
def make_folds(sessions, min_train=5, embargo=1, val_block=4):
    """Dobras expansivas: treino < embargo < validacao, cronologico."""
    folds, i = [], min_train
    while i + embargo < len(sessions):
        val = sessions[i + embargo:i + embargo + val_block]
        if len(val) < 1:
            break
        folds.append({"fold_id": f"f{len(folds)+1}",
                      "train_dates": sessions[:i],
                      "embargo_dates": sessions[i:i + embargo],
                      "validation_dates": val})
        i += val_block
    return folds


# ------------------------------------------------------------- modelos
def _sklearn_models(task):
    from sklearn.ensemble import RandomForestClassifier, \
        RandomForestRegressor
    from sklearn.linear_model import LogisticRegression, Ridge
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler
    if task == "classification":
        return {"rf_original": RandomForestClassifier(**RF_PARAMS),
                "logistic": make_pipeline(
                    StandardScaler(),
                    LogisticRegression(max_iter=1000, C=1.0))}
    return {"rf_original": RandomForestRegressor(**RF_PARAMS),
            "ridge": make_pipeline(StandardScaler(), Ridge(alpha=10.0))}


def _predict(model, task, X):
    if task == "classification":
        proba = model.predict_proba(X)
        classes = list(model.classes_)
        j = classes.index(1) if 1 in classes else None
        return [0.0] * len(X) if j is None else [float(r[j])
                                                 for r in proba]
    return [float(v) for v in model.predict(X)]


def _bootstrap_ci(per_session_values, reps=2000, seed=42):
    sessions = [v for v in per_session_values if v]
    if not sessions:
        return None
    rng = random.Random(seed)
    means = []
    for _ in range(reps):
        vals = []
        for _ in sessions:
            vals += sessions[rng.randrange(len(sessions))]
        means.append(sum(vals) / len(vals))
    means.sort()
    return [means[int(0.025 * reps)], means[int(0.975 * reps) - 1]]


def _evaluate_selection(rows, h, asset):
    """rows: (session,k,score,net_main,net0,net1) ja selecionados."""
    rows = sorted(rows)
    taken, busy_until, cur = [], -1, None
    for r in rows:  # sem sobreposicao [k+11, k+11+h) por sessao
        if r[0] != cur:
            cur, busy_until = r[0], -1
        if r[1] + 11 >= busy_until:
            taken.append(r)
            busy_until = r[1] + 11 + h
    if not taken:
        return {"events": 0}
    nets = [r[3] for r in taken]
    per_session = {}
    for r in taken:
        per_session.setdefault(r[0], []).append(r[3])
    equity, peak, dd = 0.0, 0.0, 0.0
    for v in nets:
        equity += v
        peak = max(peak, equity)
        dd = max(dd, peak - equity)
    return {"events": len(taken), "sessions": len(per_session),
            "net_mean_brl": sum(nets) / len(nets),
            "net_total_brl": sum(nets), "max_drawdown_brl": dd,
            "ci95_session_bootstrap": _bootstrap_ci(
                list(per_session.values())),
            "net_mean_slip0": sum(r[4] for r in taken) / len(taken),
            "net_mean_slip1": sum(r[5] for r in taken) / len(taken),
            "per_session_net": {s: sum(v) for s, v in
                                sorted(per_session.items())}}


def train_horizons(cache, arms=ARMS, horizons=HORIZONS,
                   model_factory=None, window="expanding",
                   rolling_sessions=10):
    if window not in ("expanding", "rolling"):
        raise ValueError("window_invalida")
    if window == "rolling":
        keep = set(cache["sessions"][-rolling_sessions:])
        cache = dict(cache, sessions=sorted(keep),
                     events=[e for e in cache["events"]
                             if e["session_date"] in keep])
    events, asset = cache["events"], cache["asset"]
    sessions = cache["sessions"]
    folds = make_folds(sessions)
    if not folds:
        return {"status": "insufficient_sessions", "sessions": sessions,
                "challenger": None, "fits_executed": 0,
                "examples_total": len(events)}
    factory = model_factory or _sklearn_models
    results, combos, fits_executed = [], 0, 0

    def usable(e, arm, h):
        v = e.get("features", {}).get(arm)
        return isinstance(v, list) and len(v) == ARM_DIMS[arm] \
            and all(_finite(x) for x in v) \
            and _outcome_prices(e, h, arm) is not None \
            and (arm == "observable"
                 or e.get("candidate_side") in (1, -1))

    for arm in arms:
        for h in horizons:
            for task in ("classification", "regression"):
                oos, baseline_scores = [], []
                train_keys, val_keys = set(), set()
                for fold in folds:
                    tr = [e for e in events if usable(e, arm, h)
                          and e["session_date"] in fold["train_dates"]]
                    va = [e for e in events if usable(e, arm, h)
                          and e["session_date"]
                          in fold["validation_dates"]]
                    if len(tr) < 50 or not va:
                        continue
                    train_keys |= {(e["session_date"], e["k"],
                                    e.get("contract", "")) for e in tr}
                    val_keys |= {(e["session_date"], e["k"],
                                  e.get("contract", "")) for e in va}
                    if task == "classification":
                        ytr = [outcome_y(e, h, arm) for e in tr]
                    elif arm == "observable":
                        # regressao observavel: movimento assinado
                        # bruto (direcao escolhida pelo sinal)
                        ytr = [signed_move_brl(e, h, arm) for e in tr]
                    else:
                        ytr = [net_markout(e, h, arm=arm) for e in tr]
                    base = sum(ytr) / len(ytr)
                    Xtr = [e["features"][arm] for e in tr]
                    Xva = [e["features"][arm] for e in va]
                    for name, model in factory(task).items():
                        model.fit(Xtr, ytr); fits_executed += 1
                        scores = _predict(model, task, Xva)
                        for e, sc in zip(va, scores):
                            oos.append((name, e["session_date"], e["k"],
                                        sc, outcome_y(e, h, arm),
                                        net_markout(e, h, arm=arm,
                                                    direction=1)
                                        if arm == "observable" else
                                        net_markout(e, h, arm=arm),
                                        net_markout(e, h, 0, arm=arm,
                                                    direction=1)
                                        if arm == "observable" else
                                        net_markout(e, h, 0, arm=arm),
                                        net_markout(e, h, 1, arm=arm,
                                                    direction=1)
                                        if arm == "observable" else
                                        net_markout(e, h, 1, arm=arm),
                                        net_markout(e, h, arm=arm,
                                                    direction=-1)
                                        if arm == "observable" else None,
                                        net_markout(e, h, 0, arm=arm,
                                                    direction=-1)
                                        if arm == "observable" else None,
                                        net_markout(e, h, 1, arm=arm,
                                                    direction=-1)
                                        if arm == "observable" else None))
                    for e in va:
                        baseline_scores.append(
                            (e["session_date"], e["k"], base,
                             outcome_y(e, h, arm),
                             net_markout(e, h, arm=arm, direction=1)
                             if arm == "observable" else
                             net_markout(e, h, arm=arm),
                             net_markout(e, h, 0, arm=arm, direction=1)
                             if arm == "observable" else
                             net_markout(e, h, 0, arm=arm),
                             net_markout(e, h, 1, arm=arm, direction=1)
                             if arm == "observable" else
                             net_markout(e, h, 1, arm=arm),
                             None, None, None))
                thresholds = CUTS if task == "classification" \
                    else REG_THRESHOLDS_BRL
                for name in sorted({r[0] for r in oos}):
                    rows = [r[1:] for r in oos if r[0] == name]
                    entry = {"arm": arm, "horizon_s": h, "task": task,
                             "model": name, "oos_events": len(rows),
                             "train_examples_unique": len(train_keys),
                             "validation_examples_unique": len(val_keys),
                             "examples_used_unique":
                                 len(train_keys | val_keys),
                             "label": "native_10s" if h == 10 else
                             "trained_own_horizon_label",
                             "selections": {}}
                    if task == "classification" and rows:
                        brier = sum((r[2] - r[3]) ** 2 for r in rows) \
                            / len(rows)
                        bb = sum((r[2] - r[3]) ** 2
                                 for r in baseline_scores) \
                            / max(1, len(baseline_scores))
                        entry["brier"] = brier
                        entry["brier_baseline_constant"] = bb
                        entry["brier_skill"] = 1 - brier / bb if bb else None
                    if task == "regression" and rows:
                        # alvo: liquido candidato (QF008) ou movimento
                        # assinado bruto (observavel = net_long+taxas)
                        def _target(r):
                            if arm != "observable":
                                return r[4]
                            e = ECON[asset]
                            return r[4] + e["fee"] + MAIN_SLIP * e["tick"]
                        mae = sum(abs(r[2] - _target(r))
                                  for r in rows) / len(rows)
                        mb = sum(abs(r[2] - _target(r))
                                 for r in baseline_scores) \
                            / max(1, len(baseline_scores))
                        entry["mae_net_brl"] = mae
                        entry["mae_baseline_mean"] = mb
                        entry["mae_skill"] = 1 - mae / mb if mb else None
                    for t in thresholds:
                        combos += 1
                        if arm == "observable" \
                                and task == "classification":
                            sel = [(r[0], r[1], r[2], r[4], r[5], r[6])
                                   for r in rows if r[2] >= t] + \
                                  [(r[0], r[1], r[2], r[7], r[8], r[9])
                                   for r in rows if r[2] <= 1 - t]
                        elif arm == "observable":
                            sel = [(r[0], r[1], r[2], r[4], r[5], r[6])
                                   for r in rows if r[2] > t] + \
                                  [(r[0], r[1], r[2], r[7], r[8], r[9])
                                   for r in rows if r[2] < -t]
                        elif task == "classification":
                            sel = [(r[0], r[1], r[2], r[4], r[5], r[6])
                                   for r in rows if r[2] >= t]
                        else:
                            sel = [(r[0], r[1], r[2], r[4], r[5], r[6])
                                   for r in rows if r[2] > t]
                        entry["selections"][str(t)] = \
                            _evaluate_selection(sel, h, asset)
                    entry["baseline_all_candidates"] = \
                        _evaluate_selection(
                            [(r[0], r[1], r[2], r[4], r[5], r[6])
                             for r in baseline_scores], h, asset)
                    results.append(entry)
    best = None
    for r in results:
        skill = r.get("brier_skill") if r["task"] == "classification" \
            else r.get("mae_skill")
        for t, sel in r["selections"].items():
            if sel.get("events", 0) >= MIN_EVENTS \
                    and sel.get("sessions", 0) >= MIN_SESSIONS \
                    and skill is not None and skill > 0 \
                    and sel["net_mean_brl"] > 0 \
                    and sel["ci95_session_bootstrap"] \
                    and sel["ci95_session_bootstrap"][0] > 0:
                cand = {"arm": r["arm"], "horizon_s": r["horizon_s"],
                        "task": r["task"], "model": r["model"],
                        "threshold": float(t), "skill": skill,
                        "selection": sel,
                        "status": "challenger_frozen_prospective_only",
                        "promotion_approved": False}
                if best is None or sel["net_mean_brl"] > \
                        best["selection"]["net_mean_brl"]:
                    best = cand
    estimator, final_fit = None, None
    if best is not None:
        arm, h, task = best["arm"], best["horizon_s"], best["task"]
        rows = [e for e in events if usable(e, arm, h)]
        y = [outcome_y(e, h, arm) if task == "classification"
             else signed_move_brl(e, h, arm) if arm == "observable"
             else net_markout(e, h, arm=arm) for e in rows]
        estimator = factory(task)[best["model"]]
        estimator.fit([e["features"][arm] for e in rows], y)
        fits_executed += 1
        final_fit = {"arm": arm, "horizon_s": h, "task": task,
                     "model": best["model"],
                     "examples": len(rows),
                     "sessions": sorted({e["session_date"]
                                         for e in rows}),
                     "feature_dim": ARM_DIMS[arm]}
        best["final_fit"] = final_fit
    return {"version": VERSION, "asset": asset,
            "cache_sha256": cache["sha256"],
            "cumulative_sha256": cache.get("cumulative_sha256",
                                           cache["sha256"]),
            "sessions": sessions, "coverage": cache["coverage"],
            "examples_total": len(events), "folds": folds,
            "combinations_tested": combos,
            "fits_executed": fits_executed,
            "selection_bias_warning": "validacao historica ja vista "
            "como selecao; nao e holdout novo",
            "main_slippage_ticks_total": MAIN_SLIP,
            "window_hypothesis": window,
            "seen_manifest": dict(sorted(SEEN_MANIFEST.items())),
            "results": results, "challenger": best,
            "_challenger_estimator": estimator,
            "promotion_approved": False, "orders_sent": 0}


# ------------------------------------------------- pipeline diario
PREDICTION_FIELDS = ("session_date", "asset", "contract", "k",
                     "model_id", "model_version", "model_pin",
                     "source", "schema", "horizon_s",
                     "predicted_at_session_sec", "decision", "side")
MIN_NEW_MATURED_REFIT = 30


class ExperienceJournal:
    """Eventos imutaveis prediction/abstention + outcome vinculados.

    Hash-chain verificada ao reabrir (prev/hash/seq); dedupe inclui
    fonte/contrato/horizonte/versao; maturacao so apos o desfecho
    observado (segundo >= k+11+h); label antecipado recusado.
    """
    def __init__(self, path):
        self.path, self.records, self.prev = path, [], "0" * 64
        self.seen, self.outcomes = set(), {}
        if os.path.exists(path):
            with open(path) as fh:
                for i, line in enumerate(fh):
                    if not line.strip():
                        continue
                    rec = json.loads(line)
                    self._verify(rec, i)
                    self._index(rec)
                    self.records.append(rec)
                    self.prev = rec["record_sha256"]

    def _verify(self, rec, seq):
        if rec.get("seq") != seq:
            raise ValueError(f"journal_seq_divergente:{seq}")
        if rec.get("prev_sha256") != self.prev:
            raise ValueError("journal_cadeia_quebrada")
        body = {k: v for k, v in rec.items() if k != "record_sha256"}
        if _sha_bytes(_canon(body)) != rec.get("record_sha256"):
            raise ValueError("journal_hash_divergente_corrompido")

    def _index(self, rec):
        self.seen.add(rec["dedupe_key"])
        if rec.get("event_type") == "outcome":
            self.outcomes[rec["prediction_id"]] = rec

    def _write(self, body):
        body["seq"] = len(self.records)
        body["prev_sha256"] = self.prev
        body["record_sha256"] = _sha_bytes(_canon(body))
        with open(self.path, "ab") as fh:
            fh.write((json.dumps(body, sort_keys=True)
                      + "\n").encode("utf-8"))
            fh.flush(); os.fsync(fh.fileno())
        self._index(body); self.records.append(body)
        self.prev = body["record_sha256"]
        return body

    @staticmethod
    def prediction_key(rec):
        return "|".join(str(rec[f]) for f in
                        ("source", "asset", "contract", "session_date",
                         "k", "model_id", "model_version", "horizon_s"))

    def append_prediction(self, rec):
        for f in PREDICTION_FIELDS:
            if rec.get(f) in (None, ""):
                raise ValueError(f"prediction_campo_ausente:{f}")
        if rec["decision"] not in ("prediction", "abstention"):
            raise ValueError("decision_invalida")
        if rec["horizon_s"] not in HORIZONS:
            raise ValueError("horizonte_invalido")
        if rec["side"] not in (1, -1, 0):
            raise ValueError("side_invalido")
        if not _finite(rec["predicted_at_session_sec"]) \
                or rec["predicted_at_session_sec"] < 0:
            raise ValueError("timestamp_predicao_invalido")
        # Tardias/precoces sao REGISTRADAS (experiencia nao se apaga),
        # rotuladas inelegiveis: elegivel exige fechamento causal do
        # bin k (k+10) e decisao ate k+11; fora disso nao treina.
        if rec.get("p") is not None and not (_finite(rec["p"])
                                             and 0 <= rec["p"] <= 1):
            raise ValueError("p_invalida")
        if rec["session_date"] in SEEN and rec.get("role") == "holdout":
            raise ValueError("sessao_vista_nao_vira_holdout")
        key = "pred|" + self.prediction_key(rec)
        if key in self.seen:
            return {"appended": False, "reason": "duplicate_experience",
                    "prediction_id": key}
        t = rec["predicted_at_session_sec"]
        eligibility = ("eligible" if rec["k"] + 10 <= t <= rec["k"] + 11
                       else "late_after_decision" if t > rec["k"] + 11
                       else "before_bin_close")
        body = dict(rec, event_type=rec["decision"], dedupe_key=key,
                    eligibility=eligibility,
                    eligible_for_decision=eligibility == "eligible",
                    prediction_id=key,
                    seen_role=SEEN_MANIFEST.get(rec["session_date"]),
                    orders_sent=0, promotion_approved=False)
        body.pop("label_matured", None)  # maturidade e derivada
        out = self._write(body)
        return {"appended": True, "prediction_id": key,
                "record_sha256": out["record_sha256"]}

    # compat: append = prediction
    def append(self, rec):
        return self.append_prediction(rec)

    def mature(self, prediction_id, *, observed_at_session_sec,
               entry_vwap=None, exit_vwap=None, missing=False,
               costs_brl=None, latency_ms=None):
        pred = next((r for r in self.records
                     if r.get("prediction_id") == prediction_id
                     and r["event_type"] in ("prediction", "abstention")),
                    None)
        if pred is None:
            raise ValueError("outcome_sem_prediction_vinculada")
        key = "outcome|" + prediction_id
        if key in self.seen:
            return {"appended": False, "reason": "duplicate_outcome"}
        deadline = pred["k"] + 11 + pred["horizon_s"]
        if not _finite(observed_at_session_sec) \
                or observed_at_session_sec < deadline:
            raise ValueError("label_antecipado_antes_do_desfecho")
        if not missing and not (_finite(entry_vwap)
                                and _finite(exit_vwap)):
            raise ValueError("outcome_precos_ausentes_ou_missing")
        body = {"event_type": "outcome", "dedupe_key": key,
                "prediction_id": prediction_id,
                "session_date": pred["session_date"],
                "asset": pred["asset"], "contract": pred["contract"],
                "source": pred["source"], "horizon_s": pred["horizon_s"],
                "observed_at_session_sec": observed_at_session_sec,
                "entry_vwap": entry_vwap, "exit_vwap": exit_vwap,
                "missing": bool(missing), "costs_brl": costs_brl,
                "latency_ms": latency_ms,
                "hypothetical_return_not_paper_fill": True,
                "orders_sent": 0, "promotion_approved": False}
        out = self._write(body)
        return {"appended": True, "record_sha256": out["record_sha256"]}

    def state(self):
        preds = [r for r in self.records
                 if r["event_type"] in ("prediction", "abstention")]
        matured = [r for r in preds
                   if r["prediction_id"] in self.outcomes
                   and not self.outcomes[r["prediction_id"]]["missing"]]
        missing = [r for r in preds
                   if r["prediction_id"] in self.outcomes
                   and self.outcomes[r["prediction_id"]]["missing"]]
        return {"predictions": preds, "matured": matured,
                "missing_outcome": missing,
                "pending": [r for r in preds
                            if r["prediction_id"] not in self.outcomes]}

    def dataset(self, since_seq=-1):
        """Dataset incremental verificavel: so maduros, com hash."""
        st = self.state()
        rows = []
        for r in st["matured"]:
            oc = self.outcomes[r["prediction_id"]]
            if oc["seq"] <= since_seq:
                continue
            t = r["predicted_at_session_sec"]
            rows.append({"prediction_id": r["prediction_id"],
                         "session_date": r["session_date"],
                         "asset": r["asset"], "contract": r["contract"],
                         "source": r["source"], "k": r["k"],
                         "horizon_s": r["horizon_s"], "side": r["side"],
                         "candidate_side": r.get("candidate_side",
                                                 r["side"]),
                         "arm": r.get("arm"),
                         "model_id": r.get("model_id"),
                         "model_version": r.get("model_version"),
                         "eligibility": r.get("eligibility") or
                         ("eligible" if r["k"] + 10 <= t <= r["k"] + 11
                          else "late_after_decision" if t > r["k"] + 11
                          else "before_bin_close"),
                         "predicted_at_session_sec": t,
                         "features": r.get("features"),
                         "feature_schema": r.get("schema"),
                         "entry_vwap": oc["entry_vwap"],
                         "exit_vwap": oc["exit_vwap"],
                         "outcome_seq": oc["seq"]})
        rows.sort(key=lambda x: x["outcome_seq"])
        return {"rows": rows, "n": len(rows),
                "sessions": sorted({r["session_date"] for r in rows}),
                "dataset_sha256": _sha_bytes(_canon(rows)),
                "journal_head_sha256": self.prev,
                "since_seq": since_seq}


def daily_pipeline_report(journal_path, cache, window="expanding",
                          last_refit_seq=-1):
    """Refit SOMENTE com novos labels maduros desde o ultimo refit;
    sessoes antigas do cache nao autorizam refit sozinhas."""
    journal = ExperienceJournal(journal_path)  # verifica cadeia
    st = journal.state()
    ds = journal.dataset(since_seq=last_refit_seq)
    by_source = {}
    for r in st["predictions"]:
        by_source[r["source"]] = by_source.get(r["source"], 0) + 1
    new_matured = ds["n"]
    enough = new_matured >= MIN_NEW_MATURED_REFIT
    return {"version": VERSION, "window_hypothesis": window,
            "experiences_total": len(st["predictions"]),
            "matured": len(st["matured"]),
            "missing_outcome": len(st["missing_outcome"]),
            "pending_label": len(st["pending"]),
            "new_matured_since_last_refit": new_matured,
            "min_new_matured_refit": MIN_NEW_MATURED_REFIT,
            "by_source_separated": by_source,
            "cache_sessions": cache["sessions"],
            "seen_manifest": dict(sorted(SEEN_MANIFEST.items())),
            "dataset_sha256": ds["dataset_sha256"],
            "journal_head_sha256": journal.prev,
            "refit_allowed": enough,
            "decision": "refit_challenger_shadow" if enough
            else "keep_collecting_no_new_matured_labels",
            "active_model_auto_adjusted": False,
            "promotion_approved": False, "orders_sent": 0}


def build_training_examples(journal, cache_asset, cache_source="Profit"):
    """Dataset por fonte/ativo/contrato/schema/arm/horizonte.

    Deduplica exemplos de treino por evento/label: N modelos prevendo
    o mesmo bin = 1 exemplo (conflito de features/precos/lado entre
    modelos exclui o evento, contado). So elegiveis, compativeis com
    a fonte/ativo do cache, features/precos/lado validados entram.
    """
    ds = journal.dataset()
    groups, rejected = {}, {}
    by_event = {}
    for r in ds["rows"]:
        arm = r.get("arm") or (r["feature_schema"]
                               if r.get("feature_schema") in ARM_DIMS
                               else None)
        gkey = "|".join(str(x) for x in (
            r["source"], r["asset"], r["contract"],
            r.get("feature_schema"), arm, r["horizon_s"]))
        g = groups.setdefault(gkey, {"source": r["source"],
                                     "asset": r["asset"],
                                     "contract": r["contract"],
                                     "schema": r.get("feature_schema"),
                                     "arm": arm,
                                     "horizon_s": r["horizon_s"],
                                     "matured_rows": 0, "examples": 0})
        g["matured_rows"] += 1

        def reject(reason):
            rejected[reason] = rejected.get(reason, 0) + 1

        if r["eligibility"] != "eligible":
            reject("ineligible_" + r["eligibility"]); continue
        if r["session_date"] in SEEN:
            reject("seen_session"); continue
        if r["source"] != cache_source:
            reject("source_incompatible_separated"); continue
        if r["asset"] != cache_asset:
            reject("asset_incompatible_separated"); continue
        if arm not in ARM_DIMS:
            reject("arm_or_schema_incompatible"); continue
        ok_schemas = (arm, CACHE_SCHEMA, "qf008_features",
                      "qf008-rf-classifier-v1") if arm != "observable" \
            else (arm, "qf-mt5-observable-rf-v1", MT5_CACHE_SCHEMA)
        if r.get("feature_schema") not in ok_schemas:
            reject("schema_incompatible"); continue
        if arm != "observable" and r["candidate_side"] not in (1, -1):
            reject("candidate_side_not_candidate"); continue
        v = r.get("features")
        if not isinstance(v, list) or len(v) != ARM_DIMS[arm] \
                or not all(_finite(x) for x in v):
            reject("features_invalid"); continue
        if not (_finite(r["entry_vwap"]) and _finite(r["exit_vwap"])
                and r["entry_vwap"] > 0 and r["exit_vwap"] > 0):
            reject("prices_invalid"); continue
        ekey = "|".join(str(x) for x in (
            r["source"], r["asset"], r["contract"], r["session_date"],
            r["k"], arm, r["horizon_s"]))
        sig = (None if arm == "observable" else r["candidate_side"],
               tuple(v), r["entry_vwap"], r["exit_vwap"])
        by_event.setdefault(ekey, {"group": gkey, "row": r, "arm": arm,
                                   "sigs": set(), "seqs": [],
                                   "prediction_ids": []})
        by_event[ekey]["sigs"].add(sig)
        by_event[ekey]["seqs"].append(r["outcome_seq"])
        by_event[ekey]["prediction_ids"].append(r["prediction_id"])
    examples, duplicates_collapsed, conflicts = [], 0, 0
    for ekey, item in sorted(by_event.items()):
        if len(item["sigs"]) > 1:
            conflicts += 1
            rejected["conflicting_models_same_event"] = \
                rejected.get("conflicting_models_same_event", 0) + 1
            continue
        r, arm, h = item["row"], item["arm"], item["row"]["horizon_s"]
        duplicates_collapsed += len(item["seqs"]) - 1
        groups[item["group"]]["examples"] += 1
        if arm == "observable":
            # alvo observavel: preco subiu; candidate_side canonico
            # +1 nao e lado candidato QF008 (kind distingue no merge)
            oc = {"y": int(r["exit_vwap"] > r["entry_vwap"]),
                  "obs_entry_vwap": r["entry_vwap"],
                  "obs_exit_vwap": r["exit_vwap"]}
            cand_side, cand_kind = 1, "observable_canonical"
        else:
            move = r["candidate_side"] * (r["exit_vwap"]
                                          - r["entry_vwap"])
            oc = {"y": int(move > 0), "entry_vwap": r["entry_vwap"],
                  "exit_vwap": r["exit_vwap"]}
            cand_side, cand_kind = r["candidate_side"], "candidate"
        examples.append({
            "asset": r["asset"], "session_date": r["session_date"],
            "k": r["k"], "contract": r["contract"],
            "source": r["source"], "candidate_side": cand_side,
            "candidate_side_kind": cand_kind,
            "features": {arm: list(r["features"])},
            "outcomes": {str(h): oc},
            "_arm": arm, "_horizon_s": h,
            "_first_outcome_seq": min(item["seqs"]),
            "_prediction_ids": item["prediction_ids"]})
    return {"examples": examples, "groups": groups,
            "rejected": rejected,
            "duplicates_collapsed": duplicates_collapsed,
            "conflicts": conflicts,
            "dataset_sha256": ds["dataset_sha256"],
            "journal_head_sha256": journal.prev,
            "journal_last_seq": len(journal.records) - 1}


def merge_examples(cache, examples):
    """Incorpora maduros compativeis ao cache cumulativo (copia).

    Indice por contrato/sessao/k (Chat 7752930826): vencimentos
    distintos na mesma sessao nao colidem. Contrato do cache
    inequivoco (evento/manifesto/declarado); exemplo sem contrato
    resolvivel no cache e contado, nao incorporado. Conflitos de
    lado/features/outcome sao contados e excluidos; duplicata exata
    do cache nao conta como incorporada. Enriquecimento de braco/
    horizonte/campo de outcome faltante conta como incorporacao.
    """
    events = json.loads(json.dumps(cache["events"]))
    by_session = cache.get("contract_by_session") or {}
    index, unresolved_cache = {}, 0
    for e in events:
        c = _event_contract(e, cache.get("contract"), by_session)
        if not c:
            unresolved_cache += 1
            continue
        e["contract"] = c
        index.setdefault((c, e["session_date"], e["k"]), e)
    incorporated = enriched = duplicates_vs_cache = 0
    conflicts = {"conflict_candidate_side": 0, "conflict_features": 0,
                 "conflict_outcome": 0, "contract_unresolved": 0,
                 "cache_contract_unresolved_events": unresolved_cache}
    incorporated_seqs, duplicate_seqs = [], []
    for ex in examples:
        arm, h = ex["_arm"], str(ex["_horizon_s"])
        contract = ex.get("contract")
        if not contract:
            conflicts["contract_unresolved"] += 1
            continue
        key = (contract, ex["session_date"], ex["k"])
        if key not in index:
            ev = {k: v for k, v in ex.items() if not k.startswith("_")}
            events.append(ev); index[key] = ev
            incorporated += 1
            incorporated_seqs.append(ex["_first_outcome_seq"])
            continue
        cur = index[key]
        # lado candidato: canonico observavel nao conflita nem fixa
        cur_kind = cur.get("candidate_side_kind") or (
            "candidate" if cur.get("candidate_side") in (1, -1)
            else None)
        ex_kind = ex.get("candidate_side_kind", "candidate")
        if cur_kind == "candidate" and ex_kind == "candidate" and \
                cur.get("candidate_side") != ex.get("candidate_side"):
            conflicts["conflict_candidate_side"] += 1
            continue
        cur_feats = cur.setdefault("features", {})
        if arm in cur_feats and cur_feats[arm] != ex["features"][arm]:
            conflicts["conflict_features"] += 1
            continue
        cur_oc = cur.setdefault("outcomes", {}).setdefault(h, {})
        ex_oc = ex["outcomes"][h]
        oc_conflict = any(f in cur_oc and cur_oc[f] != ex_oc[f]
                          for f in ex_oc if f != "y")
        # y QF008 e y observavel sao alvos distintos: nao comparar
        if oc_conflict:
            conflicts["conflict_outcome"] += 1
            continue
        changed = False
        if arm not in cur_feats:
            cur_feats[arm] = ex["features"][arm]; changed = True
        for f, v in ex_oc.items():
            if f == "y":
                continue
            if f not in cur_oc:
                cur_oc[f] = v; changed = True
        if cur_kind != "candidate" and ex_kind == "candidate":
            cur["candidate_side"] = ex["candidate_side"]
            cur["candidate_side_kind"] = "candidate"; changed = True
        if changed:
            enriched += 1; incorporated += 1
            incorporated_seqs.append(ex["_first_outcome_seq"])
        else:
            duplicates_vs_cache += 1
            duplicate_seqs.append(ex["_first_outcome_seq"])
    sessions = sorted({e["session_date"] for e in events})
    merged = dict(cache, events=events, sessions=sessions,
                  coverage={str(h): sum(1 for e in events
                                         if str(h) in e.get("outcomes", {}))
                            for h in HORIZONS})
    merged["cumulative_sha256"] = _sha_bytes(_canon(
        sorted(events, key=lambda e: (e.get("contract", ""),
                                      e["session_date"], e["k"]))))
    return merged, {"incorporated": incorporated, "enriched": enriched,
                    "duplicates_vs_cache": duplicates_vs_cache,
                    "merge_conflicts": conflicts,
                    "incorporated_example_seqs": incorporated_seqs,
                    "duplicate_example_seqs": duplicate_seqs,
                    "cumulative_events": len(events),
                    "cumulative_sessions": sessions}


def read_checkpoint(path):
    if not path or not os.path.exists(path):
        return None
    with open(path) as fh:
        return json.load(fh)


def _checkpoint_pin(payload):
    body = {k: v for k, v in payload.items()
            if k not in ("checkpoint_pin", "durability")}
    return _sha_bytes(_canon(body))


def verify_checkpoint(checkpoint, journal, cache):
    """Pin proprio + prefixo do journal + pin do cache: seq avulso
    nao e confiavel (Chat 7752930826)."""
    if checkpoint is None:
        return {"verified": False, "reason": "sem_checkpoint"}
    pin = checkpoint.get("checkpoint_pin")
    if pin is not None and pin != _checkpoint_pin(checkpoint):
        raise ValueError("checkpoint_pin_divergente")
    seq = checkpoint.get("last_refit_seq")
    if not isinstance(seq, int) or isinstance(seq, bool) or seq < -1:
        raise ValueError("checkpoint_seq_invalido")
    if seq >= len(journal.records):
        raise ValueError("checkpoint_seq_alem_do_journal")
    head = journal.records[seq]["record_sha256"] if seq >= 0 \
        else "0" * 64
    if checkpoint.get("journal_head_sha256") not in (None, head):
        raise ValueError("checkpoint_prefixo_journal_divergente")
    if checkpoint.get("cache_sha256") not in (None, cache["sha256"]):
        raise ValueError("checkpoint_cache_pin_divergente")
    base = checkpoint.get("base_cache_sha256")
    if base not in (None, cache["sha256"]):
        raise ValueError("checkpoint_base_cache_imutavel_divergente:"
                         "migracao_auditada_obrigatoria")
    return {"verified": True, "pin_present": pin is not None,
            "journal_prefix_seq": seq, "journal_prefix_head": head,
            "cache_sha256": cache["sha256"]}


def _fsync_dir(directory):
    """fsync de diretorio: POSIX; no Windows abrir diretorio falha
    (PermissionError/OSError) -- best-effort, nunca apos replace
    transformar sucesso em ambiguidade."""
    dfd = os.open(directory, os.O_RDONLY)
    try:
        os.fsync(dfd)
    finally:
        os.close(dfd)


def write_checkpoint_atomic(path, payload):
    """Checkpoint atomico compativel com Windows: temp no mesmo
    diretorio + fsync do arquivo + os.replace (atomico tambem no
    Windows) + fsync de diretorio best-effort. Falha de fsync de
    diretorio APOS o replace nao levanta: o checkpoint ja esta
    gravado e o ciclo segue deterministico; durabilidade reportada
    em payload['durability']. So chamado apos sucesso."""
    payload = dict(payload)
    payload["checkpoint_pin"] = _checkpoint_pin(payload)
    directory = os.path.dirname(os.path.abspath(path))
    os.makedirs(directory, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=directory, prefix=".ckpt-")
    replaced = False
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(json.dumps(payload, indent=1,
                                sort_keys=True).encode("utf-8"))
            fh.flush(); os.fsync(fh.fileno())
        os.replace(tmp, path)
        replaced = True
    except BaseException:
        if not replaced and os.path.exists(tmp):
            os.unlink(tmp)
        raise
    dir_fsync = True
    try:
        _fsync_dir(directory)
    except OSError:
        dir_fsync = False
    payload["durability"] = {"file_fsync": True,
                             "dir_fsync": dir_fsync,
                             "platform": sys.platform,
                             "replace_completed": True}
    return payload


def persist_artifact(report, dataset, out_dir, previous_pin=None,
                     estimator=None):
    """Persiste estimador REAL (pickle, pin de bytes) + manifesto com
    configuracao/pins/rollback, sem promocao. Sem challenger/
    estimador, registra apenas o relatorio (estimator_persisted=False)."""
    os.makedirs(out_dir, exist_ok=True)
    challenger = report.get("challenger")
    estimator_info = None
    if estimator is not None and challenger is not None:
        blob = pickle.dumps(estimator, protocol=4)
        est_sha = _sha_bytes(blob)
        est_name = "estimator-" + est_sha[:16] + ".pkl"
        est_path = os.path.join(out_dir, est_name)
        if not os.path.exists(est_path):
            with open(est_path, "wb") as fh:
                fh.write(blob); fh.flush(); os.fsync(fh.fileno())
        estimator_info = {"file": est_name, "sha256": est_sha,
                          "bytes": len(blob),
                          "config": {k: challenger.get(k) for k in
                                     ("arm", "horizon_s", "task",
                                      "model", "threshold")},
                          "final_fit": challenger.get("final_fit")}
    manifest = {"version": VERSION, "challenger": challenger,
                "estimator": estimator_info,
                "estimator_persisted": estimator_info is not None,
                "dataset_sha256": dataset.get("dataset_sha256"),
                "journal_head_sha256": dataset.get("journal_head_sha256"),
                "cache_sha256": report.get("cache_sha256"),
                "cumulative_sha256": report.get("cumulative_sha256"),
                "previous_pin_rollback": previous_pin,
                "promotion_approved": False, "orders_sent": 0,
                "status": "artifact_persisted_prospective_only"
                if estimator_info else "no_challenger_report_only"}
    manifest["artifact_pin"] = _sha_bytes(_canon(manifest))
    path = os.path.join(out_dir,
                        "artifact-" + manifest["artifact_pin"][:16]
                        + ".json")
    write_checkpoint_atomic(path, manifest)
    return {"path": path, "artifact_pin": manifest["artifact_pin"],
            "estimator_persisted": manifest["estimator_persisted"],
            "estimator_sha256": estimator_info["sha256"]
            if estimator_info else None,
            "status": manifest["status"]}


def load_artifact(manifest_path, expected_pin=None):
    """Recupera artefato verificando pin do manifesto e pin de bytes
    do estimador ANTES de desserializar (arquivo local confiavel)."""
    with open(manifest_path) as fh:
        manifest = json.load(fh)
    pin = manifest.pop("artifact_pin", None)
    manifest.pop("checkpoint_pin", None)  # escrita atomica generica
    manifest.pop("durability", None)
    if _sha_bytes(_canon(manifest)) != pin:
        raise ValueError("artifact_pin_divergente")
    if expected_pin and pin != expected_pin:
        raise ValueError("artifact_pin_esperado_divergente")
    manifest["artifact_pin"] = pin
    estimator = None
    if manifest.get("estimator"):
        est_path = os.path.join(os.path.dirname(
            os.path.abspath(manifest_path)), manifest["estimator"]["file"])
        blob = open(est_path, "rb").read()
        if _sha_bytes(blob) != manifest["estimator"]["sha256"]:
            raise ValueError("estimator_bytes_pin_divergente")
        estimator = pickle.loads(blob)
    return {"manifest": manifest, "estimator": estimator}


def run_cycle(cache, journal_path=None, checkpoint_path=None,
              artifact_dir=None, model_factory=None, window="expanding",
              rolling_sessions=10, arms=ARMS, horizons=HORIZONS,
              cache_source=None, min_new_matured=MIN_NEW_MATURED_REFIT,
              static_fit=False, initial_last_refit_seq=-1, bootstrap=False,
              min_bootstrap_sessions=10, allow_cache_migration=False,
              migration_reason=None):
    """Gatilho ANTES do fit: sem novos labels maduros compativeis
    desde o checkpoint, ZERO fits. Com novos, incorpora ao cache
    cumulativo, treina, persiste estimador e so entao avanca o
    checkpoint atomicamente. static_fit = fit historico autorizado
    no cache pinado, sem journal/gatilho e sem avancar checkpoint."""
    cache_source = cache_source or cache.get("source", "Profit")
    if arms == ARMS and cache_source == "MT5":
        arms = MT5_ARMS
    if static_fit or not journal_path:
        report = train_horizons(cache, arms=arms, horizons=horizons,
                                model_factory=model_factory,
                                window=window,
                                rolling_sessions=rolling_sessions)
        report["cycle"] = {"mode": "static_historical_fit",
                           "trigger_checked": False}
        if artifact_dir:
            report["artifact"] = persist_artifact(
                report, {"dataset_sha256": None,
                         "journal_head_sha256": None}, artifact_dir,
                estimator=report.get("_challenger_estimator"))
        return report
    checkpoint_path = checkpoint_path or (journal_path + ".checkpoint.json")
    checkpoint = read_checkpoint(checkpoint_path)
    migration = None
    if checkpoint and checkpoint.get("base_cache_sha256") not in \
            (None, cache["sha256"]):
        if not (allow_cache_migration and migration_reason):
            raise ValueError("base_cache_imutavel_divergente:"
                             "migracao_auditada_obrigatoria")
        migration = {"previous_base_cache_sha256":
                     checkpoint["base_cache_sha256"],
                     "new_base_cache_sha256": cache["sha256"],
                     "reason": migration_reason,
                     "audited_migration": True}
        checkpoint = dict(checkpoint, base_cache_sha256=cache["sha256"],
                          cache_sha256=cache["sha256"],
                          cache_migration=migration)
        checkpoint["checkpoint_pin"] = _checkpoint_pin(checkpoint)
    last_refit_seq = checkpoint["last_refit_seq"] if checkpoint \
        else initial_last_refit_seq
    journal = ExperienceJournal(journal_path)  # verifica hash-chain
    checkpoint_check = verify_checkpoint(checkpoint, journal, cache)
    built = build_training_examples(journal, cache["asset"], cache_source)
    # merge ANTES do gatilho (em memoria): gatilho conta so exemplos
    # realmente incorporados desde o checkpoint, nao duplicatas do
    # cache nem conflitos (Chat 7752930826)
    merged, merge_info = merge_examples(cache, built["examples"])
    incorporated_new = [seq for seq in
                        merge_info["incorporated_example_seqs"]
                        if seq > last_refit_seq]
    new_examples = incorporated_new
    cycle = {"mode": "daily_experience_cycle", "trigger_checked": True,
             "checkpoint_path": checkpoint_path,
             "last_refit_seq_before": last_refit_seq,
             "journal_last_seq": built["journal_last_seq"],
             "journal_head_sha256": built["journal_head_sha256"],
             "groups": built["groups"], "rejected": built["rejected"],
             "duplicates_collapsed": built["duplicates_collapsed"],
             "conflicts": built["conflicts"],
             "compatible_examples_total": len(built["examples"]),
             "checkpoint_verification": checkpoint_check,
             "cache_source": cache_source,
             "cache_contract_unambiguous":
                 cache.get("contract_unambiguous"),
             "merge_conflicts": merge_info["merge_conflicts"],
             "duplicates_vs_cache": merge_info["duplicates_vs_cache"],
             "incorporated_total": merge_info["incorporated"],
             "new_matured_examples_since_checkpoint": len(new_examples),
             "min_new_matured_refit": min_new_matured,
             "dataset_sha256": built["dataset_sha256"],
             "bootstrap_requested": bool(bootstrap),
             "base_cache_sha256": (checkpoint or {}).get(
                 "base_cache_sha256", cache["sha256"]),
             "base_cache_immutable": True,
             "cache_migration": migration,
             "merged_sessions": merge_info["cumulative_sessions"],
             "min_bootstrap_sessions": min_bootstrap_sessions}
    bootstrap_fit = False
    if bootstrap and checkpoint is None:
        if len(merge_info["cumulative_sessions"]) < \
                min_bootstrap_sessions:
            return {"version": VERSION,
                    "status": "bootstrap_insufficient_sessions",
                    "fits_executed": 0, "challenger": None,
                    "cache_sha256": cache["sha256"],
                    "examples_total": len(cache["events"]),
                    "cycle": cycle, "checkpoint_advanced": False,
                    "promotion_approved": False, "orders_sent": 0}
        bootstrap_fit = True
        cycle["bootstrap_fit"] = True
        cycle["bootstrap_note"] = (
            "primeiro fit explicito sobre cache base pinado; "
            "labels do journal ja na base nao sao duplicatas que "
            "bloqueiam; depois so incrementos novos disparam")
    elif bootstrap and checkpoint is not None:
        cycle["bootstrap_fit"] = False
        cycle["bootstrap_note"] = "checkpoint_existente_bootstrap_ja_feito"
    if len(new_examples) < min_new_matured and not bootstrap_fit:
        return {"version": VERSION, "status": "no_fit_trigger_not_met",
                "fits_executed": 0, "challenger": None,
                "cache_sha256": cache["sha256"],
                "examples_total": len(cache["events"]),
                "cycle": cycle, "checkpoint_advanced": False,
                "promotion_approved": False, "orders_sent": 0}
    cycle.update({k: v for k, v in merge_info.items()
                  if k not in ("incorporated_example_seqs",
                               "duplicate_example_seqs")})
    report = train_horizons(merged, arms=arms, horizons=horizons,
                            model_factory=model_factory, window=window,
                            rolling_sessions=rolling_sessions)
    report["cycle"] = cycle
    artifact = None
    if artifact_dir:
        artifact = persist_artifact(
            report, built, artifact_dir,
            previous_pin=(checkpoint or {}).get("artifact_pin"),
            estimator=report.get("_challenger_estimator"))
        report["artifact"] = artifact
    # checkpoint SO apos fit + persistencia com sucesso
    new_checkpoint = {
        "last_refit_seq": built["journal_last_seq"],
        "journal_head_sha256": built["journal_head_sha256"],
        "dataset_sha256": built["dataset_sha256"],
        "cache_sha256": cache["sha256"],
        "base_cache_sha256": cache["sha256"],
        "base_cache_immutable": True,
        "bootstrap": bootstrap_fit,
        "cache_migration": migration,
        "cumulative_sha256": merged["cumulative_sha256"],
        "artifact_pin": artifact["artifact_pin"] if artifact else None,
        "fits_executed": report["fits_executed"],
        "examples_total": report["examples_total"],
        "promotion_approved": False, "orders_sent": 0}
    written = write_checkpoint_atomic(checkpoint_path, new_checkpoint)
    report["checkpoint"] = written
    report["checkpoint_advanced"] = True
    report["status"] = ("bootstrap_fit_checkpoint_created" if bootstrap_fit
                        else "fit_executed_checkpoint_advanced")
    return report


# ------------------------------------------------------------- testes
def _fixture_cache(n_sessions=14, per=80, asset="WDO"):
    rng = random.Random(7)
    events = []
    for s in range(n_sessions):
        day = f"2026-11-{11+s:02d}" if 11 + s <= 30 else f"2026-12-{s-19:02d}"
        for i in range(per):
            signal = rng.uniform(-1, 1)
            feats = {arm: [signal] + [rng.uniform(-1, 1)] * (d - 1)
                      for arm, d in ARM_DIMS.items()}
            outcomes = {}
            for h in HORIZONS:
                if rng.random() < 0.1:
                    continue
                move = signal * 2 + rng.uniform(-1, 1)
                outcomes[str(h)] = {
                    "y": int(move > 0), "entry_vwap": 5640.0,
                    "exit_vwap": 5640.0 + move}
            outcomes.setdefault("10", {"y": 1, "entry_vwap": 5640.0,
                                       "exit_vwap": 5641.0})
            events.append({"asset": asset, "session_date": day,
                           "contract": "WDOF27", "source": "Profit",
                           "k": 33300 + i * 10, "candidate_side": 1,
                           "features": feats, "outcomes": outcomes})
    return {"events": events, "sha256": "f" * 64, "asset": asset,
            "source": "Profit", "schema": CACHE_SCHEMA,
            "contract": "WDOF27", "contracts": ["WDOF27"],
            "contract_by_session": {},
            "contract_unambiguous": True,
            "sessions": sorted({e["session_date"] for e in events}),
            "coverage": {str(h): sum(1 for e in events
                                     if str(h) in e["outcomes"])
                         for h in HORIZONS}}


class _StubModel:
    """Modelo fixture: score = primeira feature (sinal)."""
    fit_count = 0

    def fit(self, X, y):
        _StubModel.fit_count += 1
        self.classes_ = [0, 1]
        self.base_ = sum(y) / len(y)
        return self

    def predict_proba(self, X):
        return [[1 - min(0.99, max(0.01, 0.5 + x[0] / 4)),
                 min(0.99, max(0.01, 0.5 + x[0] / 4))] for x in X]

    def predict(self, X):
        return [x[0] * 20 - 7.4 for x in X]


def self_test():
    checks = []

    def check(cond, name):
        checks.append((name, bool(cond)))
        assert cond, name

    cache = _fixture_cache()
    folds = make_folds(cache["sessions"])
    check(folds and all(max(f["train_dates"]) < min(f["embargo_dates"])
                        < min(f["validation_dates"]) for f in folds),
          "splits cronologicos embargo")
    out = train_horizons(cache, arms=("mini_original",),
                         horizons=(10, 120),
                         model_factory=lambda task: {"stub": _StubModel()})
    check(out["combinations_tested"] == 2 * (len(CUTS)
          + len(REG_THRESHOLDS_BRL)), "combinacoes contadas")
    cls = [r for r in out["results"] if r["task"] == "classification"]
    reg = [r for r in out["results"] if r["task"] == "regression"]
    check(cls and reg and all(r["oos_events"] > 0 for r in cls + reg),
          "classificacao e regressao OOS")
    check(all("brier_skill" in r for r in cls)
          and all("mae_skill" in r for r in reg), "skill vs baseline")
    check(all(r["label"] == "trained_own_horizon_label"
              for r in cls if r["horizon_s"] == 120),
          "rotulo proprio do horizonte")
    check(out["orders_sent"] == 0 and not out["promotion_approved"],
          "sem promocao/ordens")
    # cache pin / sessao vista
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        p = os.path.join(td, "cache.jsonl")
        with open(p, "w") as fh:
            for e in cache["events"][:5]:
                fh.write(json.dumps(e) + "\n")
        loaded = load_cache(p)
        check(loaded["asset"] == "WDO" and len(loaded["events"]) == 5,
              "cache JSONL carrega")
        try:
            load_cache(p, expected_sha256="0" * 64)
            check(False, "pin divergente recusa")
        except ValueError:
            check(True, "pin divergente recusa")
        # journal: prediction/outcome, dedupe, cadeia, maturacao
        jp = os.path.join(td, "journal.jsonl")
        j = ExperienceJournal(jp)
        rec = {"session_date": "2026-12-16", "asset": "WDO",
               "contract": "WDOG27", "k": 33300, "model_id": "champion",
               "model_version": "v1", "model_pin": "pin1",
               "source": "MT5", "schema": "obs21", "horizon_s": 60,
               "predicted_at_session_sec": 33310, "p": 0.61, "side": 1,
               "decision": "abstention", "reason": "below_cut",
               "features": [0.1] * 21}
        r1 = j.append_prediction(rec)
        check(r1["appended"], "journal prediction append")
        check(not j.append_prediction(rec)["appended"],
              "journal dedupe contrato/horizonte/versao")
        rec2 = dict(rec, contract="WDOF27")
        check(j.append_prediction(rec2)["appended"],
              "contrato diferente nao deduplica")
        try:
            j.mature(r1["prediction_id"],
                     observed_at_session_sec=33300 + 11 + 59,
                     entry_vwap=5640.0, exit_vwap=5641.0)
            check(False, "label antecipado recusado")
        except ValueError:
            check(True, "label antecipado recusado")
        check(j.mature(r1["prediction_id"],
                       observed_at_session_sec=33300 + 11 + 60,
                       entry_vwap=5640.0, exit_vwap=5641.0)["appended"],
              "maturacao apos desfecho")
        check(not j.mature(r1["prediction_id"],
                           observed_at_session_sec=33400,
                           entry_vwap=5640.0,
                           exit_vwap=5641.0)["appended"],
              "outcome duplicado idempotente")
        j2 = ExperienceJournal(jp)  # reabre verificando cadeia
        check(len(j2.records) == 3 and len(j2.state()["matured"]) == 1,
              "recovery verifica hash-chain")
        ds = j2.dataset()
        check(ds["n"] == 1 and ds["dataset_sha256"],
              "dataset incremental maduros")
        # corrupcao detectada
        lines = open(jp).read().splitlines()
        bad = json.loads(lines[0]); bad["p"] = 0.99
        open(jp, "w").write(json.dumps(bad) + "\n"
                            + "\n".join(lines[1:]) + "\n")
        try:
            ExperienceJournal(jp)
            check(False, "corrupcao detectada")
        except ValueError:
            check(True, "corrupcao detectada")
        # refit so com novos maduros (cache antigo nao autoriza)
        jp2 = os.path.join(td, "journal2.jsonl")
        jj = ExperienceJournal(jp2)
        for i in range(MIN_NEW_MATURED_REFIT):
            rr = dict(rec, k=33300 + i * 100,
                      predicted_at_session_sec=33310 + i * 100)
            pid = jj.append_prediction(rr)["prediction_id"]
            jj.mature(pid, observed_at_session_sec=rr["k"] + 71,
                      entry_vwap=5640.0, exit_vwap=5641.0)
        rep = daily_pipeline_report(jp2, cache)
        check(rep["new_matured_since_last_refit"]
              == MIN_NEW_MATURED_REFIT and rep["refit_allowed"]
              and not rep["active_model_auto_adjusted"],
              "refit so com novos labels maduros")
        rep0 = daily_pipeline_report(jp2, cache,
                                     last_refit_seq=10 ** 9)
        check(not rep0["refit_allowed"], "sem novos maduros sem refit")
        art = persist_artifact({"challenger": None,
                                "cache_sha256": "x"}, jj.dataset(), td)
        check(os.path.exists(art["path"]) and art["artifact_pin"],
              "artefato/pin/rollback persistido")
        # nova sessao aumenta dataset
        before = jj.dataset()["n"]
        rr = dict(rec, session_date="2026-12-17", k=33300)
        pid = jj.append_prediction(rr)["prediction_id"]
        jj.mature(pid, observed_at_session_sec=33371,
                  entry_vwap=5640.0, exit_vwap=5642.0)
        check(jj.dataset()["n"] == before + 1,
              "nova sessao aumenta dataset")
        # ---- teste decisivo Chat 7752397294: gatilho antes do fit
        jp3 = os.path.join(td, "journal3.jsonl")
        ckpt = os.path.join(td, "checkpoint.json")
        artdir = os.path.join(td, "artifacts")
        j3 = ExperienceJournal(jp3)

        def add_session(day, n=40, models=5):
            for i in range(n):
                signal = -0.9 + 1.8 * i / (n - 1)
                k = 33300 + i * 100
                for m in range(models):  # 5 modelos, mesmo evento
                    rr = {"session_date": day, "asset": "WDO",
                          "contract": "WDOF27", "k": k,
                          "model_id": f"model{m}", "model_version": "v1",
                          "model_pin": "pin1", "source": "Profit",
                          "schema": "mini_original", "arm": "mini_original",
                          "horizon_s": 60,
                          "predicted_at_session_sec": k + 10,
                          "p": 0.6, "side": 1, "candidate_side": 1,
                          "decision": "prediction",
                          "features": [signal, 0.0, 0.0, 0.0]}
                    pid = j3.append_prediction(rr)["prediction_id"]
                    j3.mature(pid, observed_at_session_sec=k + 71,
                              entry_vwap=5640.0,
                              exit_vwap=5640.0 + signal * 2)

        factory = lambda t: {"stub": _StubModel()}
        add_session("2026-12-16")
        # tardia + precoce: registradas, inelegiveis, nao treinam
        for t_off, tag in ((30, "late"), (5, "early")):
            rr = {"session_date": "2026-12-16", "asset": "WDO",
                  "contract": "WDOF27", "k": 40000, "model_id": tag,
                  "model_version": "v1", "model_pin": "pin1",
                  "source": "Profit", "schema": "mini_original",
                  "arm": "mini_original", "horizon_s": 60,
                  "predicted_at_session_sec": 40000 + t_off, "p": 0.6,
                  "side": 1, "candidate_side": 1,
                  "decision": "abstention", "reason": tag,
                  "features": [0.5, 0.0, 0.0, 0.0]}
            pid = j3.append_prediction(rr)["prediction_id"]
            j3.mature(pid, observed_at_session_sec=40071,
                      entry_vwap=5640.0, exit_vwap=5641.0)
        _StubModel.fit_count = 0
        cyc1 = run_cycle(cache, jp3, ckpt, artdir,
                         model_factory=factory,
                         arms=("mini_original",), horizons=(60,))
        check(cyc1["fits_executed"] > 0
              and _StubModel.fit_count == cyc1["fits_executed"],
              "ciclo1 fit executado apos gatilho")
        check(cyc1["cycle"]["new_matured_examples_since_checkpoint"] == 40
              and cyc1["cycle"]["duplicates_collapsed"] == 160,
              "5 modelos mesmo evento = 1 exemplo (dedupe)")
        check(cyc1["cycle"]["rejected"].get(
                  "ineligible_late_after_decision") == 1
              and cyc1["cycle"]["rejected"].get(
                  "ineligible_before_bin_close") == 1,
              "tardia/precoce registradas inelegiveis")
        check(cyc1["examples_total"] == len(cache["events"]) + 40
              and cyc1["checkpoint_advanced"],
              "nova sessao aumenta exemplos cumulativos")
        check(cyc1["challenger"] is not None
              and cyc1["artifact"]["estimator_persisted"],
              "estimador real persistido")
        loaded_art = load_artifact(cyc1["artifact"]["path"],
                                   cyc1["artifact"]["artifact_pin"])
        sample = [[0.8, 0.0, 0.0, 0.0], [-0.8, 0.0, 0.0, 0.0]]
        task = cyc1["challenger"]["task"]
        check(_predict(loaded_art["estimator"], task, sample)
              == _predict(cyc1["_challenger_estimator"], task, sample),
              "artefato recarregado predict identico")
        ckpt_bytes = open(ckpt, "rb").read()
        # segunda execucao sem novos labels: ZERO fits
        _StubModel.fit_count = 0
        cyc2 = run_cycle(cache, jp3, ckpt, artdir,
                         model_factory=factory,
                         arms=("mini_original",), horizons=(60,))
        check(cyc2["fits_executed"] == 0 and _StubModel.fit_count == 0
              and not cyc2["checkpoint_advanced"]
              and open(ckpt, "rb").read() == ckpt_bytes,
              "duas execucoes sem novos labels = zero fits")
        # nova sessao: fit que falha NAO avanca checkpoint
        add_session("2026-12-17")

        def bad_factory(t):
            raise RuntimeError("fit_falhou_fixture")
        try:
            run_cycle(cache, jp3, ckpt, artdir,
                      model_factory=bad_factory,
                      arms=("mini_original",), horizons=(60,))
            check(False, "fit falho propaga erro")
        except RuntimeError:
            check(open(ckpt, "rb").read() == ckpt_bytes,
                  "checkpoint so avanca apos sucesso")
        cyc3 = run_cycle(cache, jp3, ckpt, artdir,
                         model_factory=factory,
                         arms=("mini_original",), horizons=(60,))
        check(cyc3["fits_executed"] > 0
              and cyc3["examples_total"]
              == cyc1["examples_total"] + 40
              and cyc3["challenger"]["final_fit"]["examples"]
              > cyc1["challenger"]["final_fit"]["examples"],
              "nova sessao aumenta exemplos usados no fit")
        check(read_checkpoint(ckpt)["last_refit_seq"]
              == cyc3["cycle"]["journal_last_seq"],
              "checkpoint atomico no head do journal")
        # window rolling altera o fit (sessoes usadas)
        out_r = train_horizons(cache, arms=("mini_original",),
                               horizons=(10,), window="rolling",
                               rolling_sessions=8,
                               model_factory=lambda t: {"stub": _StubModel()})
        check(len(out_r["sessions"]) == 8
              and out_r["window_hypothesis"] == "rolling",
              "window rolling altera fit")
        # ---- v4 Chat 7752930826: merge por contrato/conflitos,
        # checkpoint pin/prefixo, Windows, dataset MT5 observavel
        def ex(contract, day, k, side=1, feat=None, entry=5640.0,
               exit_=5641.0, seq=1, arm="mini_original"):
            return {"asset": "WDO", "session_date": day, "k": k,
                    "contract": contract, "source": "Profit",
                    "candidate_side": side,
                    "candidate_side_kind": "candidate",
                    "features": {arm: feat or [0.1, 0.0, 0.0, 0.0]},
                    "outcomes": {"60": {"y": 1, "entry_vwap": entry,
                                        "exit_vwap": exit_}},
                    "_arm": arm, "_horizon_s": 60,
                    "_first_outcome_seq": seq, "_prediction_ids": []}
        base_ev = cache["events"][0]
        mrg, info = merge_examples(cache, [
            ex("WDOG27", base_ev["session_date"], base_ev["k"], seq=1),
            ex("WDOF27", base_ev["session_date"], base_ev["k"],
               side=-1, seq=2),
            ex("WDOF27", base_ev["session_date"], base_ev["k"],
               feat=[9.0, 0, 0, 0], seq=3),
            ex("WDOF27", "2026-12-16", 33300, seq=4),
            ex("WDOF27", "2026-12-16", 33300, exit_=5642.0, seq=5),
            ex("WDOF27", "2026-12-16", 33300, seq=6)])
        check(info["incorporated"] == 2
              and info["duplicates_vs_cache"] == 1
              and info["merge_conflicts"]["conflict_candidate_side"] == 1
              and info["merge_conflicts"]["conflict_features"] == 1
              and info["merge_conflicts"]["conflict_outcome"] == 1
              and info["cumulative_events"] == len(cache["events"]) + 2,
              "merge contrato sem colisao; conflitos/duplicata contados")
        # cache sem contrato: manifesto resolve; sem manifesto merge
        # de evento existente nao incorpora como duplicata silenciosa
        p2 = os.path.join(td, "cache2.jsonl")
        ev_nc = {k: v for k, v in base_ev.items() if k != "contract"}
        open(p2, "w").write(json.dumps(ev_nc) + "\n")
        man = os.path.join(td, "cache2.manifest.json")
        open(man, "w").write(json.dumps({
            "schema": CACHE_SCHEMA, "asset": "WDO",
            "contract_by_session": {base_ev["session_date"]: "WDOF27"},
            "cache_sha256": _sha_bytes(open(p2, "rb").read())}))
        loaded2 = load_cache(p2, manifest_path=man)
        check(loaded2["contract_unambiguous"]
              and loaded2["events"][0]["contract"] == "WDOF27",
              "contrato do cache via manifesto conferido")
        try:
            open(man, "w").write(json.dumps(
                {"cache_sha256": "0" * 64, "contract": "WDOF27"}))
            load_cache(p2, manifest_path=man)
            check(False, "manifesto pin divergente recusa")
        except ValueError:
            check(True, "manifesto pin divergente recusa")
        # checkpoint: pin + prefixo journal + pin cache
        ck = read_checkpoint(ckpt)
        check(ck.get("checkpoint_pin") == _checkpoint_pin(ck)
              and verify_checkpoint(ck, ExperienceJournal(jp3),
                                    cache)["verified"],
              "checkpoint pin/prefixo/cache verificados")
        bad_ck = dict(ck, journal_head_sha256="0" * 64)
        bad_ck["checkpoint_pin"] = _checkpoint_pin(bad_ck)
        try:
            verify_checkpoint(bad_ck, ExperienceJournal(jp3), cache)
            check(False, "prefixo journal divergente recusa")
        except ValueError:
            check(True, "prefixo journal divergente recusa")
        # Windows: fsync de diretorio indisponivel apos replace nao
        # levanta nem deixa ciclo ambiguo
        orig_fsync_dir = globals()["_fsync_dir"]
        globals()["_fsync_dir"] = lambda d: (_ for _ in ()).throw(
            PermissionError("windows_dir_fsync"))
        try:
            wp = os.path.join(td, "win-checkpoint.json")
            written = write_checkpoint_atomic(
                wp, {"last_refit_seq": 3, "orders_sent": 0})
        finally:
            globals()["_fsync_dir"] = orig_fsync_dir
        check(os.path.exists(wp)
              and written["durability"]["dir_fsync"] is False
              and written["durability"]["replace_completed"]
              and read_checkpoint(wp)["checkpoint_pin"]
              == written["checkpoint_pin"],
              "checkpoint Windows sem fsync diretorio nao ambiguo")
        # dataset MT5 proprio: observavel 21 + braco, treino separado
        mt5_events = []
        rng = random.Random(11)
        for si in range(14):
            day = f"2026-11-{11+si:02d}" if 11 + si <= 30 \
                else f"2026-12-{si-19:02d}"
            for i in range(80):
                signal = rng.uniform(-1, 1)
                mt5_events.append({
                    "asset": "WDO", "session_date": day, "k": 33300 + i * 10,
                    "contract": "WDOF27", "source": "MT5",
                    "candidate_side": 1,
                    "candidate_side_kind": "candidate",
                    "features": {"observable": [signal] + [0.0] * 20,
                                 "mini_original": [signal, 0, 0, 0]},
                    "outcomes": {"10": {
                        "entry_vwap": 5640.0,
                        "exit_vwap": 5640.0 + signal,
                        "obs_entry_vwap": 5640.0,
                        "obs_exit_vwap": 5640.0 + signal * 2}}})
        p3 = os.path.join(td, "mt5cache.jsonl")
        open(p3, "w").write("\n".join(json.dumps(e)
                                      for e in mt5_events) + "\n")
        mt5_cache = load_cache(p3, schema=MT5_CACHE_SCHEMA)
        out_mt5 = train_horizons(
            mt5_cache, arms=("observable", "mini_original"),
            horizons=(10,),
            model_factory=lambda t: {"stub": _StubModel()})
        check(mt5_cache["source"] == "MT5"
              and {r["arm"] for r in out_mt5["results"]}
              == {"observable", "mini_original"}
              and out_mt5["fits_executed"] > 0,
              "dataset MT5 observavel+braco treina separado")
    # bootstrap: cache construido do proprio journal (duplicatas)
    # nao bloqueia primeiro fit; base imutavel depois
    with tempfile.TemporaryDirectory() as td:
        jp = os.path.join(td, "exp.jsonl"); ck = os.path.join(td, "ck.json")
        j = ExperienceJournal(jp)
        days = [f"2026-11-{11+i:02d}" for i in range(12)]
        for day in days:
            for i in range(40):
                k = 33300 + i * 100
                r = j.append_prediction({
                    "session_date": day, "asset": "WDO",
                    "contract": "WDOF27", "k": k, "model_id": "m",
                    "model_version": "qf008-rf-classifier-v1",
                    "model_pin": "pin", "source": "MT5", "schema": "qf008-rf-classifier-v1",
                    "arm": "mini_original", "horizon_s": 60,
                    "predicted_at_session_sec": k + 10.5, "p": 0.6,
                    "side": 1, "candidate_side": 1,
                    "decision": "prediction",
                    "features": [0.5, 0, 0, 0]})
                j.mature(r["prediction_id"],
                         observed_at_session_sec=k + 72,
                         entry_vwap=5640.0, exit_vwap=5641.0)
        built_b = build_training_examples(j, "WDO", "MT5")
        empty = {"events": [], "sha256": "0" * 64, "asset": "WDO",
                 "sessions": [], "coverage": {}, "source": "MT5",
                 "schema": MT5_CACHE_SCHEMA, "contract": "WDOF27",
                 "contract_by_session": {},
                 "contract_unambiguous": True}
        base_cache, _bi = merge_examples(empty, built_b["examples"])
        base_cache["sha256"] = base_cache["cumulative_sha256"]
        base_cache["source"] = "MT5"; base_cache["schema"] = MT5_CACHE_SCHEMA
        no_boot = run_cycle(base_cache, jp, ck, None,
                            arms=("mini_original",), horizons=(60,),
                            cache_source="MT5",
                            model_factory=lambda t: {"stub": _StubModel()})
        check(no_boot["fits_executed"] == 0
              and no_boot["cycle"]["duplicates_vs_cache"] > 0,
              "sem bootstrap duplicatas da base nao disparam")
        boot = run_cycle(base_cache, jp, ck, None, bootstrap=True,
                         arms=("mini_original",), horizons=(60,),
                         cache_source="MT5",
                            model_factory=lambda t: {"stub": _StubModel()})
        check(boot["status"] == "bootstrap_fit_checkpoint_created"
              and boot["checkpoint"]["base_cache_sha256"]
              == base_cache["sha256"]
              and boot["checkpoint"]["bootstrap"] is True,
              "bootstrap explicito primeiro fit base pinada")
        again = run_cycle(base_cache, jp, ck, None, bootstrap=True,
                          arms=("mini_original",), horizons=(60,),
                          cache_source="MT5",
                            model_factory=lambda t: {"stub": _StubModel()})
        check(again["fits_executed"] == 0,
              "bootstrap repetido sem novos labels zero fits")
        regen = dict(base_cache, sha256="f" * 64)
        try:
            run_cycle(regen, jp, ck, None, arms=("mini_original",),
                      horizons=(60,), cache_source="MT5",
                            model_factory=lambda t: {"stub": _StubModel()})
            regen_refused = False
        except ValueError:
            regen_refused = True
        check(regen_refused,
              "pin base regenerado sem migracao recusado")
        mig = run_cycle(regen, jp, ck, None, arms=("mini_original",),
                        horizons=(60,), cache_source="MT5",
                        allow_cache_migration=True,
                        migration_reason="fixture_migracao_auditada",
                        model_factory=lambda t: {"stub": _StubModel()})
        check(mig["cycle"]["cache_migration"]["audited_migration"],
              "migracao auditada registrada")
        few = dict(base_cache, events=base_cache["events"][:40],
                   sessions=days[:1], sha256="e" * 64)
        ck2 = os.path.join(td, "ck2.json")
        ins = run_cycle(few, os.path.join(td, "empty.jsonl"), ck2, None, bootstrap=True,
                        arms=("mini_original",), horizons=(60,),
                        cache_source="MT5",
                            model_factory=lambda t: {"stub": _StubModel()})
        check(ins["status"] == "bootstrap_insufficient_sessions"
              and ins["fits_executed"] == 0
              and not os.path.exists(ck2),
              "bootstrap sessoes insuficientes sem checkpoint")
    print(f"qf_horizon_trainer self-test {len(checks)}/{len(checks)} OK")
    for name, _ in checks:
        print(" -", name)
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--cache")
    ap.add_argument("--cache-sha256")
    ap.add_argument("--cache-source", default=None,
                    help="fonte do cache (padrao: schema); experiencias "
                         "de outra fonte ficam separadas")
    ap.add_argument("--cache-schema", default=CACHE_SCHEMA,
                    choices=sorted(CACHE_SCHEMAS),
                    help="qf008_profit_event_cache_v1 ou dataset MT5 "
                         "proprio qf_mt5_event_cache_v1")
    ap.add_argument("--cache-manifest",
                    help="manifesto do cache: contract/"
                         "contract_by_session/cache_sha256 conferidos")
    ap.add_argument("--cache-contract",
                    help="contrato inequivoco do cache (se eventos/"
                         "manifesto nao declaram)")
    ap.add_argument("--arms",
                    help="bracos separados por virgula (padrao: "
                         "QF008 Profit; observable+QF008 no MT5)")
    ap.add_argument("--out")
    ap.add_argument("--journal")
    ap.add_argument("--checkpoint",
                    help="checkpoint last_refit_seq (padrao: "
                         "<journal>.checkpoint.json)")
    ap.add_argument("--bootstrap", action="store_true",
                    help="primeiro fit explicito sobre cache base "
                         "pinado (sem checkpoint), se sessoes "
                         "suficientes; depois base imutavel + "
                         "incrementos")
    ap.add_argument("--min-bootstrap-sessions", type=int, default=10)
    ap.add_argument("--allow-cache-migration", action="store_true",
                    help="migracao auditada da base (exige "
                         "--migration-reason); sem isso pin da base "
                         "divergente recusa")
    ap.add_argument("--migration-reason")
    ap.add_argument("--static-fit", action="store_true",
                    help="fit historico autorizado no cache pinado, "
                         "sem gatilho de journal")
    ap.add_argument("--min-new-matured", type=int,
                    default=MIN_NEW_MATURED_REFIT)
    ap.add_argument("--window", default="expanding",
                    choices=("expanding", "rolling"))
    ap.add_argument("--rolling-sessions", type=int, default=10)
    ap.add_argument("--dataset-out")
    ap.add_argument("--artifact-dir")
    ap.add_argument("--last-refit-seq", type=int, default=-1,
                    help="seq inicial apenas se ainda nao ha checkpoint")
    ap.add_argument("--emit-schedule", action="store_true",
                    help="imprime especificacao do ciclo pos-pregao "
                         "(descricao apenas, NAO instala agendamento)")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if a.emit_schedule:
        print(json.dumps({
            "cycle": "pos_pregao_fora_do_horario_execucao",
            "installed": False,
            "note": "descricao apenas; Galego instala a tarefa "
                    "local na VM e confirma execucao",
            "steps": ["maturar outcomes", "dataset incremental",
                      "gatilho: novos maduros compativeis>=30",
                      "fit cumulativo", "persistir estimador/pin",
                      "checkpoint atomico apos sucesso",
                      "relatorio manter/rejeitar sem promocao"],
            "idempotent": True, "orders_sent": 0}, indent=1))
        return 0
    if not a.cache:
        ap.error("--cache obrigatorio (ou --self-test/--emit-schedule)")
    cache = load_cache(a.cache, a.cache_sha256,
                       manifest_path=a.cache_manifest,
                       contract=a.cache_contract, schema=a.cache_schema)
    arms = tuple(x.strip() for x in a.arms.split(",")) if a.arms else ARMS
    bad = [x for x in arms if x not in ARM_DIMS]
    if bad:
        ap.error("bracos invalidos: " + ",".join(bad))
    # Gatilho ANTES do fit quando ha journal (run_cycle); sem journal
    # ou com --static-fit, fit historico estatico autorizado.
    report = run_cycle(cache, journal_path=a.journal,
                       checkpoint_path=a.checkpoint,
                       artifact_dir=a.artifact_dir, window=a.window,
                       rolling_sessions=a.rolling_sessions,
                       cache_source=a.cache_source, arms=arms,
                       min_new_matured=a.min_new_matured,
                       static_fit=a.static_fit,
                       initial_last_refit_seq=a.last_refit_seq,
                       bootstrap=a.bootstrap,
                       min_bootstrap_sessions=a.min_bootstrap_sessions,
                       allow_cache_migration=a.allow_cache_migration,
                       migration_reason=a.migration_reason)
    report.pop("_challenger_estimator", None)
    if a.dataset_out and a.journal:
        ds = ExperienceJournal(a.journal).dataset()
        open(a.dataset_out, "wb").write(
            json.dumps(ds, indent=1, sort_keys=True).encode("utf-8"))
    text = json.dumps(report, indent=1, sort_keys=True)
    if a.out:
        open(a.out, "wb").write(text.encode("utf-8"))
    print(text[:4000])
    print("status:", report.get("status"),
          "fits_executed:", report.get("fits_executed"))
    print("challenger:", json.dumps(report.get("challenger"))[:500])
    return 0


if __name__ == "__main__":
    sys.exit(main())
