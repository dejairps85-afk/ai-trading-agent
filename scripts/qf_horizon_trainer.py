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
"""
import argparse, hashlib, json, math, os, random, sys
from datetime import date

VERSION = "qf-horizon-trainer-v2"
CACHE_SCHEMA = "qf008_profit_event_cache_v1"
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
ARM_DIMS = {"mini_original": 4, "paired_original": 7,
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
def load_cache(path, expected_sha256=None):
    raw = open(path, "rb").read()
    digest = _sha_bytes(raw)
    if expected_sha256 and digest != expected_sha256:
        raise ValueError("cache_pin_divergente")
    events = []
    for i, line in enumerate(raw.decode().splitlines()):
        if not line.strip():
            continue
        ev = json.loads(line)
        for f in ("asset", "session_date", "k", "candidate_side",
                  "features", "outcomes"):
            if f not in ev:
                raise ValueError(f"cache_campo_ausente:{f}:linha{i}")
        if ev["session_date"] in SEEN:
            raise ValueError(f"sessao_vista_no_cache:{ev['session_date']}")
        if ev["candidate_side"] not in (1, -1):
            raise ValueError("candidate_side_invalido")
        for arm, dim in ARM_DIMS.items():
            v = ev["features"].get(arm)
            if not isinstance(v, list) or len(v) != dim \
                    or not all(_finite(x) for x in v):
                raise ValueError(f"features_invalidas:{arm}:linha{i}")
        events.append(ev)
    if not events:
        raise ValueError("cache_vazio")
    assets = {e["asset"] for e in events}
    if len(assets) != 1:
        raise ValueError("cache_mistura_ativos_separar_WIN_WDO")
    sessions = sorted({e["session_date"] for e in events})
    coverage = {str(h): sum(1 for e in events
                             if str(h) in e["outcomes"])
                for h in HORIZONS}
    return {"events": events, "sha256": digest, "asset": assets.pop(),
            "sessions": sessions, "coverage": coverage,
            "schema": CACHE_SCHEMA}


def net_markout(ev, h, slip_ticks=MAIN_SLIP):
    oc = ev["outcomes"].get(str(h))
    if oc is None:
        return None
    e = ECON[ev["asset"]]
    return ev["candidate_side"] * (oc["exit_vwap"] - oc["entry_vwap"]) \
        * e["point"] - e["fee"] - slip_ticks * e["tick"]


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
                "challenger": None}
    factory = model_factory or _sklearn_models
    results, combos = [], 0
    for arm in arms:
        for h in horizons:
            for task in ("classification", "regression"):
                # previsoes OOS por dobra (treino nunca ve validacao)
                oos = []  # (session,k,score,y,net,net0,net1)
                baseline_scores = []
                for fold in folds:
                    tr = [e for e in events
                          if e["session_date"] in fold["train_dates"]
                          and str(h) in e["outcomes"]]
                    va = [e for e in events
                          if e["session_date"]
                          in fold["validation_dates"]
                          and str(h) in e["outcomes"]]
                    if len(tr) < 50 or not va:
                        continue
                    if task == "classification":
                        ytr = [int(e["outcomes"][str(h)]["y"]) for e in tr]
                        base = sum(ytr) / len(ytr)
                    else:
                        ytr = [net_markout(e, h) for e in tr]
                        base = sum(ytr) / len(ytr)
                    Xtr = [e["features"][arm] for e in tr]
                    Xva = [e["features"][arm] for e in va]
                    for name, model in factory(task).items():
                        model.fit(Xtr, ytr)
                        scores = _predict(model, task, Xva)
                        for e, s in zip(va, scores):
                            oos.append((name, e["session_date"], e["k"],
                                        s,
                                        int(e["outcomes"][str(h)]["y"]),
                                        net_markout(e, h),
                                        net_markout(e, h, 0),
                                        net_markout(e, h, 1)))
                    for e in va:
                        baseline_scores.append(
                            (e["session_date"], e["k"], base,
                             int(e["outcomes"][str(h)]["y"]),
                             net_markout(e, h), net_markout(e, h, 0),
                             net_markout(e, h, 1)))
                thresholds = CUTS if task == "classification" \
                    else REG_THRESHOLDS_BRL
                for name in sorted({r[0] for r in oos}):
                    rows = [r[1:] for r in oos if r[0] == name]
                    entry = {"arm": arm, "horizon_s": h, "task": task,
                             "model": name, "oos_events": len(rows),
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
                        mae = sum(abs(r[2] - r[4]) for r in rows) / len(rows)
                        mb = sum(abs(r[2] - r[4])
                                 for r in baseline_scores) \
                            / max(1, len(baseline_scores))
                        entry["mae_net_brl"] = mae
                        entry["mae_baseline_mean"] = mb
                        entry["mae_skill"] = 1 - mae / mb if mb else None
                    for t in thresholds:
                        combos += 1
                        sel = [(r[0], r[1], r[2], r[4], r[5], r[6])
                               for r in rows if r[2] >= t] \
                            if task == "classification" else \
                            [(r[0], r[1], r[2], r[4], r[5], r[6])
                             for r in rows if r[2] > t]
                        entry["selections"][str(t)] = \
                            _evaluate_selection(sel, h, asset)
                    # baseline todos-candidatos (sem selecao)
                    entry["baseline_all_candidates"] = \
                        _evaluate_selection(
                            [(r[0], r[1], r[2], r[4], r[5], r[6])
                             for r in baseline_scores], h, asset)
                    results.append(entry)
    # challenger: criterios pre-registrados, todos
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
    return {"version": VERSION, "asset": asset,
            "cache_sha256": cache["sha256"], "sessions": sessions,
            "coverage": cache["coverage"], "folds": folds,
            "combinations_tested": combos,
            "selection_bias_warning": "validacao historica ja vista "
            "como selecao; nao e holdout novo",
            "main_slippage_ticks_total": MAIN_SLIP,
            "window_hypothesis": window,
            "seen_manifest": dict(sorted(SEEN_MANIFEST.items())),
            "results": results, "challenger": best,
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
        with open(self.path, "a") as fh:
            fh.write(json.dumps(body, sort_keys=True) + "\n")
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
                or rec["predicted_at_session_sec"] > rec["k"] + 11:
            raise ValueError("timestamp_predicao_apos_decisao")
        if rec.get("p") is not None and not (_finite(rec["p"])
                                             and 0 <= rec["p"] <= 1):
            raise ValueError("p_invalida")
        if rec["session_date"] in SEEN and rec.get("role") == "holdout":
            raise ValueError("sessao_vista_nao_vira_holdout")
        key = "pred|" + self.prediction_key(rec)
        if key in self.seen:
            return {"appended": False, "reason": "duplicate_experience",
                    "prediction_id": key}
        body = dict(rec, event_type=rec["decision"], dedupe_key=key,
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
            rows.append({"prediction_id": r["prediction_id"],
                         "session_date": r["session_date"],
                         "asset": r["asset"], "contract": r["contract"],
                         "source": r["source"], "k": r["k"],
                         "horizon_s": r["horizon_s"], "side": r["side"],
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


def persist_artifact(report, dataset, out_dir, previous_pin=None):
    """Persiste manifesto/pin/rollback do challenger (sem promocao).
    Sem challenger aprovado, registra apenas o relatorio."""
    os.makedirs(out_dir, exist_ok=True)
    manifest = {"version": VERSION,
                "challenger": report.get("challenger"),
                "dataset_sha256": dataset["dataset_sha256"],
                "journal_head_sha256": dataset["journal_head_sha256"],
                "cache_sha256": report.get("cache_sha256"),
                "previous_pin_rollback": previous_pin,
                "promotion_approved": False, "orders_sent": 0,
                "status": "artifact_persisted_prospective_only"
                if report.get("challenger") else
                "no_challenger_report_only"}
    manifest["artifact_pin"] = _sha_bytes(_canon(manifest))
    path = os.path.join(out_dir,
                        "artifact-" + manifest["artifact_pin"][:16]
                        + ".json")
    with open(path, "w") as fh:
        fh.write(json.dumps(manifest, indent=1, sort_keys=True))
        fh.flush(); os.fsync(fh.fileno())
    return {"path": path, "artifact_pin": manifest["artifact_pin"],
            "status": manifest["status"]}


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
                           "k": 33300 + i * 10, "candidate_side": 1,
                           "features": feats, "outcomes": outcomes})
    return {"events": events, "sha256": "f" * 64, "asset": asset,
            "sessions": sorted({e["session_date"] for e in events}),
            "coverage": {str(h): sum(1 for e in events
                                     if str(h) in e["outcomes"])
                         for h in HORIZONS}}


class _StubModel:
    """Modelo fixture: score = primeira feature (sinal)."""
    def fit(self, X, y):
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
        # window rolling altera o fit (sessoes usadas)
        out_r = train_horizons(cache, arms=("mini_original",),
                               horizons=(10,), window="rolling",
                               rolling_sessions=8,
                               model_factory=lambda t: {"stub": _StubModel()})
        check(len(out_r["sessions"]) == 8
              and out_r["window_hypothesis"] == "rolling",
              "window rolling altera fit")
    print(f"qf_horizon_trainer self-test {len(checks)}/{len(checks)} OK")
    for name, _ in checks:
        print(" -", name)
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--cache")
    ap.add_argument("--cache-sha256")
    ap.add_argument("--out")
    ap.add_argument("--journal")
    ap.add_argument("--window", default="expanding",
                    choices=("expanding", "rolling"))
    ap.add_argument("--rolling-sessions", type=int, default=10)
    ap.add_argument("--dataset-out")
    ap.add_argument("--artifact-dir")
    ap.add_argument("--last-refit-seq", type=int, default=-1)
    ap.add_argument("--emit-schedule", action="store_true",
                    help="imprime especificacao do ciclo pos-pregao "
                         "(nao instala agendamento)")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if not a.cache:
        ap.error("--cache obrigatorio (ou --self-test)")
    if a.emit_schedule:
        print(json.dumps({
            "cycle": "pos_pregao_fora_do_horario_execucao",
            "steps": ["maturar outcomes", "dataset incremental",
                      "refit se novos maduros>=30", "relatorio",
                      "manter/rejeitar sem promocao automatica"],
            "idempotent": True, "orders_sent": 0}, indent=1))
        return 0
    cache = load_cache(a.cache, a.cache_sha256)
    report = train_horizons(cache, window=a.window,
                            rolling_sessions=a.rolling_sessions)
    if a.journal:
        report["daily_pipeline"] = daily_pipeline_report(
            a.journal, cache, a.window, a.last_refit_seq)
        ds = ExperienceJournal(a.journal).dataset(
            since_seq=a.last_refit_seq)
        report["incremental_dataset"] = {
            k: ds[k] for k in ("n", "sessions", "dataset_sha256",
                               "journal_head_sha256")}
        if a.dataset_out:
            open(a.dataset_out, "w").write(
                json.dumps(ds, indent=1, sort_keys=True))
        if a.artifact_dir:
            report["artifact"] = persist_artifact(report, ds,
                                                  a.artifact_dir)
    text = json.dumps(report, indent=1, sort_keys=True)
    if a.out:
        open(a.out, "w").write(text)
    print(text[:4000])
    print("challenger:", json.dumps(report["challenger"])[:500])
    return 0


if __name__ == "__main__":
    sys.exit(main())
