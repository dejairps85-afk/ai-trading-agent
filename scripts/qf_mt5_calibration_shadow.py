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

VERSION = "qf-mt5-calibration-shadow-v2"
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


TARGET_OBSERVABLE = "price_up_vwap_k11_k21"
TARGET_QF008 = "candidate_side_correct_vwap_k11_k21"
HORIZON_S = 10
ECONOMICS = {"WDO": {"point_brl": 10.0, "tick_brl": 5.0, "fee_brl": 2.40},
             "WIN": {"point_brl": 0.20, "tick_brl": 1.0, "fee_brl": 1.00}}
ARM_FEATURE_COUNT = {"mini_original": 4, "paired_original": 7,
                     "mini_extended": 14, "paired_extended": 27}


def model_target(manifest):
    return (TARGET_OBSERVABLE if manifest["schema"] ==
            "qf-mt5-observable-rf-v1" else TARGET_QF008)


def load_pinned_model(manifest, expected_sha256, allow_fixture=False):
    """Modelo pinado fail-closed (observavel ou QF008); sem ordens.

    Fixture recusada por padrao (Chat 7742397313): so com
    allow_fixture=True explicito (teste). Verifica nomes/ordem de
    features (observavel = 21 nomes do ensaio; QF008 = contagem do
    braco declarado), asset e corte de treino quando declarados.
    """
    if not isinstance(manifest, dict) or \
            manifest.get("schema") not in SCHEMAS:
        raise ValueError("schema_nao_suportado")
    if manifest.get("config_profile") == "fixture" and not allow_fixture:
        raise ValueError("fixture_nao_autorizada")
    if manifest.get("order_permission") or \
            manifest.get("promotion_approved"):
        raise ValueError("modelo_com_permissao_indevida")
    if manifest.get("cut_selected") is not None:
        raise ValueError("cut_selected_deve_ser_none")
    body = {k: v for k, v in manifest.items() if k != "manifest_sha256"}
    if _canonical_sha256(body) != manifest.get("manifest_sha256"):
        raise ValueError("manifest_sha256_autocontido_divergente")
    if expected_sha256 != manifest["manifest_sha256"]:
        raise ValueError("pin_externo_divergente")
    names = manifest.get("feature_names")
    if not names or not manifest.get("trees"):
        raise ValueError("modelo_sem_features_ou_arvores")
    if len(set(names)) != len(names):
        raise ValueError("feature_names_duplicados")
    if manifest["schema"] == "qf-mt5-observable-rf-v1":
        from qf_mt5_observable_features import FEATURE_NAMES
        if tuple(names) != FEATURE_NAMES:
            raise ValueError("feature_names_observavel_divergentes")
    else:
        arm = manifest.get("arm")
        if arm is not None and ARM_FEATURE_COUNT.get(arm) != len(names):
            raise ValueError("feature_names_divergentes_do_braco")
    asset = manifest.get("asset")
    if asset is not None and asset not in ECONOMICS:
        raise ValueError("asset_invalido")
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
    return total[1] / len(manifest["trees"])


def outcome_y(target, entry_vwap, exit_vwap, candidate_side=None):
    """Desfecho por alvo: alta != acerto do lado candidato."""
    if target == TARGET_OBSERVABLE:
        return int(exit_vwap > entry_vwap)
    if target == TARGET_QF008:
        if candidate_side not in (1, -1):
            raise ValueError("lado_candidato_obrigatorio_qf008")
        return int(candidate_side * (exit_vwap - entry_vwap) > 0)
    raise ValueError("alvo_desconhecido")


def _outcome_for(outcomes, key, target):
    """outcomes[key][target] = {entry_vwap, exit_vwap, horizon_s,
    candidate_side?, outcome_timestamp?}. Formato antigo {y,markout}
    unico p/ todos os modelos e RECUSADO (Galego 7742477587)."""
    if not outcomes or key not in outcomes:
        return None
    per_target = outcomes[key]
    if not isinstance(per_target, dict) or \
            ("y" in per_target or "markout_brl" in per_target):
        raise ValueError("desfecho_sem_alvo_recusado:" + str(key))
    oc = per_target.get(target)
    if oc is None:
        return None
    if oc.get("horizon_s", HORIZON_S) != HORIZON_S:
        raise ValueError("horizonte_divergente:" + str(key))
    return oc


def shadow_inference(models, records, *, outcomes=None,
                     allow_fixture=False, prospective=False):
    """Inferencia SHADOW; fixture recusada salvo allow_fixture=True.

    Semantica por schema (Chat 7742397313): observavel estima ALTA
    (long p>=cut, short p<=1-cut); QF008 estima ACERTO DO LADO
    CANDIDATO original (so p>=cut conta, direcao = lado candidato
    registrado; p<=1-cut NAO e entrada contraria). Desfechos
    vinculados por (key, alvo, horizonte, lado); markout por
    modelo/corte/slippage, sem sobrepor, com custos; nao e fill.
    Log de previsao por modelo/sessao/bin com horario de decisao,
    anterior ao desfecho; outcomes retrospectivos nao sao prova
    prospectiva (prospective so rotula coleta ao vivo declarada).
    """
    loaded = {name: load_pinned_model(m, pin,
                                      allow_fixture=allow_fixture)
              for name, (m, pin) in models.items()}
    per = {name: {"probabilities": [], "abstentions": Counter(),
                  "candidates_by_cut": {"%.2f" % c: 0 for c in CUTS},
                  "latency_ms": [], "rows": []} for name in loaded}
    prediction_log = []
    for rec in records:
        for name, manifest in loaded.items():
            target = model_target(manifest)
            vec = (rec.get("features") or {}).get(name)
            if vec is None:
                per[name]["abstentions"]["features_ausentes"] += 1
                continue
            side = None
            if target == TARGET_QF008:
                side = (rec.get("candidate_sides") or {}).get(
                    name, rec.get("candidate_side"))
                if side not in (1, -1):
                    per[name]["abstentions"][
                        "lado_candidato_ausente"] += 1
                    continue
            t0 = time.perf_counter()
            try:
                p = _predict(manifest, vec)
            except ValueError as exc:
                per[name]["abstentions"][str(exc)] += 1
                continue
            latency = (time.perf_counter() - t0) * 1000
            per[name]["latency_ms"].append(latency)
            per[name]["probabilities"].append(p)
            row = {"key": rec["key"], "session": rec.get("session"),
                   "bin": rec.get("bin"), "probability": p,
                   "candidate_side": side,
                   "decision_timestamp": rec.get("decision_timestamp"),
                   "quality": rec.get("quality")}
            per[name]["rows"].append(row)
            prediction_log.append(dict(
                row, model=name, target=target, horizon_s=HORIZON_S,
                asset=manifest.get("asset") or rec.get("asset"),
                logged_before_outcome=True,
                prospective=bool(prospective)))
            for c in CUTS:
                if target == TARGET_OBSERVABLE:
                    if p >= c or p <= 1 - c:
                        per[name]["candidates_by_cut"]["%.2f" % c] += 1
                elif p >= c:
                    per[name]["candidates_by_cut"]["%.2f" % c] += 1
    out = {"version": VERSION, "mode": "shadow_only", "orders_sent": 0,
           "order_permission": False, "cut_selected": None,
           "prospective": bool(prospective),
           "records": len(records), "models": {},
           "prediction_log": prediction_log}
    for name, manifest in loaded.items():
        d, target = per[name], model_target(manifest)
        probs = d["probabilities"]
        entry = {"schema": manifest["schema"], "target": target,
                 "asset": manifest.get("asset"),
                 "arm": manifest.get("arm"),
                 "training_cutoff": manifest.get("training_cutoff")
                 or manifest.get("artifact_cutoff"),
                 "inferences": len(probs),
                 "abstentions": dict(d["abstentions"]),
                 "candidates_by_cut_reported_only":
                     d["candidates_by_cut"],
                 "candidate_rule": (
                     "long_p>=cut_short_p<=1-cut"
                     if target == TARGET_OBSERVABLE else
                     "somente_p>=cut_direcao_lado_candidato"),
                 "probability_distribution": (
                     {"min": min(probs), "max": max(probs),
                      "mean": sum(probs) / len(probs),
                      "share_ge_0.60": sum(p >= 0.60 for p in probs)
                      / len(probs)} if probs else None),
                 "inference_latency_ms": (
                     {"mean": sum(d["latency_ms"]) / len(d["latency_ms"]),
                      "max": max(d["latency_ms"]),
                      "note": "so inferencia local; nao end-to-end"}
                     if d["latency_ms"] else None)}
        if outcomes:
            ys, ps, events = [], [], []
            for row in d["rows"]:
                oc = _outcome_for(outcomes, row["key"], target)
                if oc is None:
                    continue
                if target == TARGET_QF008 and \
                        oc.get("candidate_side", row["candidate_side"]) \
                        != row["candidate_side"]:
                    raise ValueError("lado_desfecho_divergente:"
                                     + str(row["key"]))
                ys.append(outcome_y(target, oc["entry_vwap"],
                                    oc["exit_vwap"],
                                    row["candidate_side"]))
                ps.append(row["probability"])
                events.append((row, oc))
            if ys:
                entry["posterior_calibration"] = calibration_report(ys, ps)
                entry["posterior_outcomes"] = len(ys)
                entry["markout_by_cut"] = _markout_by_cut(
                    manifest, target, events)
                entry["markout_note"] = (
                    "posterior por alvo/lado; nao fill, nao antecipado; "
                    "retrospectivo nao e prova prospectiva")
        out["models"][name] = entry
    return out


def _markout_by_cut(manifest, target, events):
    """Markout liquido por corte/slippage, sem sobrepor [k+11,k+21)."""
    asset = manifest.get("asset") or "WDO"
    eco = ECONOMICS[asset]
    result = {}
    for cut in CUTS:
        for slip in (0, 1, 2):
            taken, busy_until, nets = 0, None, []
            for row, oc in sorted(events, key=lambda e: (
                    str(e[0].get("session")), e[0].get("bin") or 0)):
                p = row["probability"]
                if target == TARGET_OBSERVABLE:
                    direction = 1 if p >= cut else (
                        -1 if p <= 1 - cut else 0)
                else:
                    direction = row["candidate_side"] if p >= cut else 0
                if not direction:
                    continue
                k = row.get("bin")
                if k is not None and busy_until is not None and \
                        (row.get("session"), k) < busy_until:
                    continue
                gross = direction * (oc["exit_vwap"] - oc["entry_vwap"]) \
                    * eco["point_brl"]
                nets.append(gross - eco["fee_brl"]
                            - slip * eco["tick_brl"])
                taken += 1
                if k is not None:
                    busy_until = (row.get("session"), k + HORIZON_S)
            result["cut_%.2f_slip_%d" % (cut, slip)] = {
                "events": taken, "net_brl": sum(nets),
                "fee_brl": eco["fee_brl"], "asset": asset}
    return result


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


class Mt5ShadowRunner:
    """Ligacao read-only MT5 -> shadow (Chat 7742397313).

    Conta DEMO confirmada fail-closed; copy_ticks_range ALL do par
    mini/cheio em janelas sobrepostas com dedupe por multiset,
    watermarks por simbolo, tick tardio contado (nunca reescreve bin
    fechado), bins 10s emitidos uma vez apos watermark de sessao
    >= k+11 (janela fechada + decisao), aquecimento sinalizado,
    heartbeat por estagio e log de previsao ANTES do desfecho
    (desfecho anexado depois, com timestamp, por alvo/lado).
    Replay historico rotulado prospective=False. Sem ordens.
    """

    def __init__(self, mt5, models, *, mini, full, session_date,
                 shift_seconds, hypothesis, allow_fixture=False,
                 prospective=False, retention_s=900):
        from qf_mt5_shadow_link import confirm_demo, validate_pair
        self.asset = validate_pair(mini, full)
        self.mt5, self.models = mt5, models
        self.mini, self.full = mini, full
        self.session_date = session_date
        self.shift_seconds, self.hypothesis = shift_seconds, hypothesis
        self.allow_fixture, self.prospective = allow_fixture, prospective
        self.retention_s = retention_s
        self.demo = confirm_demo(mt5)
        self.buffers = {mini: [], full: []}
        self.watermarks_msc = {mini: None, full: None}
        self.emitted_bins = set()
        self.records, self.outcomes = [], {}
        self.prediction_log = []
        self.heartbeat = {}
        self.counters = Counter()
        self.polls = 0
        # valida pins/fixture ja na construcao (fail-closed)
        for manifest, pin in models.values():
            load_pinned_model(manifest, pin, allow_fixture=allow_fixture)

    def _beat(self, stage):
        self.heartbeat[stage] = time.time()

    @staticmethod
    def _rows(raw):
        rows = []
        for r in (raw if raw is not None else []):
            if isinstance(r, dict):
                rows.append(r)
            else:
                rows.append({f: (r[f].item() if hasattr(r[f], "item")
                                 else r[f]) for f in
                             ("time", "bid", "ask", "last", "volume",
                              "time_msc", "flags", "volume_real")})
        return rows

    def _ingest(self, symbol, rows):
        seen = Counter(self._key(r) for r in self.buffers[symbol])
        batch = Counter()
        for r in rows:
            key = self._key(r)
            batch[key] += 1
            if batch[key] <= seen[key]:
                self.counters["duplicates_discarded"] += 1
                continue
            wm = self.watermarks_msc[symbol]
            if wm is not None and r["time_msc"] < wm:
                self.counters["late_ticks"] += 1
                continue
            self.buffers[symbol].append(r)
            if wm is None or r["time_msc"] > wm:
                self.watermarks_msc[symbol] = r["time_msc"]
        wm = self.watermarks_msc[symbol]
        if wm is not None:
            floor = wm - self.retention_s * 1000
            before = len(self.buffers[symbol])
            self.buffers[symbol] = [r for r in self.buffers[symbol]
                                    if r["time_msc"] >= floor]
            self.counters["pruned_ticks"] += before - len(
                self.buffers[symbol])

    @staticmethod
    def _key(r):
        return (r["time_msc"], r["bid"], r["ask"], r["last"],
                r["volume"], r["volume_real"], r["flags"])

    def _session_second(self, symbol):
        wm = self.watermarks_msc[symbol]
        if wm is None:
            return None
        from datetime import datetime, timezone
        dt = datetime.fromtimestamp(wm // 1000 + self.shift_seconds,
                                    tz=timezone.utc)
        return dt.hour * 3600 + dt.minute * 60 + dt.second

    def poll(self, *, from_epoch, to_epoch):
        if not self.demo["demo_confirmed"]:
            raise ValueError("conta_demo_nao_confirmada_fail_closed")
        self.polls += 1
        self._beat("coletor")
        flag_all = getattr(self.mt5, "COPY_TICKS_ALL", 0)
        for symbol in (self.mini, self.full):
            raw = self.mt5.copy_ticks_range(symbol, from_epoch,
                                            to_epoch, flag_all)
            self._ingest(symbol, self._rows(raw))
        self._beat("ingestao")
        records = self._closed_bin_records()
        self._beat("features")
        if records:
            result = shadow_inference(
                self.models, records, allow_fixture=self.allow_fixture,
                prospective=self.prospective)
            self.prediction_log.extend(result["prediction_log"])
            self.records.extend(records)
            self.counters["bins_emitted"] += len(records)
        self._beat("inferencia")
        self._attach_outcomes()
        self._beat("desfecho")
        return {"poll": self.polls, "watermarks_msc":
                dict(self.watermarks_msc),
                "heartbeat": dict(self.heartbeat),
                "counters": dict(self.counters),
                "prediction_log_entries": len(self.prediction_log),
                "outcomes_attached": len(self.outcomes),
                "orders_sent": 0}

    def _build(self):
        from qf_mt5_data_profile import build_bins as profile_bins
        from qf_mt5_observable_features import build_observable_bins
        kw = dict(shift_seconds=self.shift_seconds,
                  hypothesis=self.hypothesis,
                  session_date=self.session_date)
        obs_mini = build_observable_bins(self.buffers[self.mini],
                                         symbol=self.mini, role="mini",
                                         **kw)
        obs_full = build_observable_bins(self.buffers[self.full],
                                         symbol=self.full, role="full",
                                         **kw)
        prof_mini = profile_bins(self.buffers[self.mini],
                                 symbol=self.mini, role="mini", **kw)
        prof_full = profile_bins(self.buffers[self.full],
                                 symbol=self.full, role="full", **kw)
        return obs_mini, obs_full, prof_mini, prof_full

    def _closed_bin_records(self):
        from qf_mt5_data_profile import candidates, feature_vectors
        from qf_mt5_observable_features import TICK, _features
        sec_mini = self._session_second(self.mini)
        sec_full = self._session_second(self.full)
        if sec_mini is None or sec_full is None:
            return []
        watermark_sec = min(sec_mini, sec_full)
        obs_mini, obs_full, prof_mini, prof_full = self._build()
        cand = candidates(prof_mini["bins"])
        records = []
        for k in sorted(obs_mini["bins"]):
            if k in self.emitted_bins or watermark_sec < k + 11:
                continue
            self.emitted_bins.add(k)
            features, sides = {}, {}
            for name, (manifest, _pin) in self.models.items():
                if model_target(manifest) == TARGET_OBSERVABLE:
                    features[name] = _features(
                        obs_mini["bins"], obs_full["bins"], k,
                        TICK[self.asset])
                else:
                    arm = manifest.get("arm")
                    vecs = feature_vectors(prof_mini["bins"],
                                           prof_full["bins"], k,
                                           cand[k]) if k in cand else {}
                    features[name] = vecs.get(arm)
                    if k in cand:
                        sides[name] = cand[k]
            records.append({
                "key": "%s|%d" % (self.session_date, k),
                "session": self.session_date, "bin": k,
                "asset": self.asset, "features": features,
                "candidate_sides": sides,
                "decision_timestamp": k + 11,
                "quality": {"warmup_complete": k - 60 in
                            obs_mini["bins"],
                            "hypothesis": self.hypothesis,
                            "unknown_flags_mini":
                                obs_mini["unknown_flags_histogram"]}})
        return records

    def _attach_outcomes(self):
        sec = self._session_second(self.mini)
        if sec is None:
            return
        obs_mini, _of, prof_mini, _pf = self._build()
        for rec in self.records:
            k = rec["bin"]
            if rec["key"] in self.outcomes or sec < k + 21:
                continue
            per_target = {}
            for target, prices in (
                    (TARGET_OBSERVABLE, obs_mini["prices"]),
                    (TARGET_QF008, prof_mini["prices"])):
                if k + 11 in prices and k + 21 in prices:
                    entry = prices[k + 11][0] / prices[k + 11][1]
                    exit_ = prices[k + 21][0] / prices[k + 21][1]
                    oc = {"entry_vwap": entry, "exit_vwap": exit_,
                          "horizon_s": HORIZON_S,
                          "outcome_timestamp": time.time()}
                    sides = rec.get("candidate_sides") or {}
                    if sides:
                        oc["candidate_side"] = next(iter(sides.values()))
                    per_target[target] = oc
            if per_target:
                self.outcomes[rec["key"]] = per_target

    def report(self):
        result = shadow_inference(
            self.models, self.records, outcomes=self.outcomes or None,
            allow_fixture=self.allow_fixture,
            prospective=self.prospective)
        result["runner"] = {
            "mini": self.mini, "full": self.full,
            "session_date": self.session_date,
            "hypothesis": self.hypothesis, "demo": self.demo,
            "polls": self.polls,
            "watermarks_msc": dict(self.watermarks_msc),
            "heartbeat": dict(self.heartbeat),
            "counters": dict(self.counters),
            "prediction_log_before_outcome": True,
            "prospective": self.prospective}
        return result


def _fixture_model(schema="qf-mt5-observable-rf-v1", arm=None):
    if schema == "qf-mt5-observable-rf-v1":
        from qf_mt5_observable_features import FEATURE_NAMES
        names = list(FEATURE_NAMES)
    else:
        names = ["f%d" % i for i in range(ARM_FEATURE_COUNT[arm])]
    manifest = {"schema": schema, "config_profile": "fixture",
                "asset": "WDO", "arm": arm,
                "feature_names": names, "classes": [0, 1],
                "cut_selected": None, "promotion_approved": False,
                "order_permission": False,
                "trees": [{"nodes": [
                    {"feature": 0, "threshold": 0.5, "left": 1,
                     "right": 2, "counts": [10.0, 10.0]},
                    {"leaf_counts": [2.0, 8.0]},
                    {"leaf_counts": [8.0, 2.0]}]}]}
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
    check(len(wf["windows"]) == 2 and wf["pooled"]["n"] == 8,
          "walk_forward")
    try:
        walk_forward_calibration([{"train_dates": ["2026-12-10"],
                                   "test_date": "2026-12-10",
                                   "y": y, "p": p}])
        check(False, "leakage_recusado")
    except ValueError:
        check(True, "leakage_recusado")
    obs = _fixture_model()
    bits = _fixture_model("qf008-rf-classifier-v1", "mini_original")
    models = {"obs": (obs, obs["manifest_sha256"]),
              "bits": (bits, bits["manifest_sha256"])}
    # fixture recusada por padrao (Chat 7742397313)
    try:
        shadow_inference(models, [])
        check(False, "fixture_default_recusada")
    except ValueError:
        check(True, "fixture_default_recusada")
    # Aceitacao Galego 7742477587: preco subiu, lado candidato venda
    # -> observavel y=1, braco QF008 y=0; p alto nos dois.
    vec_obs = [0.0] * 21
    rec = {"key": "s|33300", "session": "s", "bin": 33300,
           "decision_timestamp": 33311,
           "features": {"obs": vec_obs, "bits": [0.0, 0, 0, -1]},
           "candidate_sides": {"bits": -1}}
    outcomes = {"s|33300": {
        TARGET_OBSERVABLE: {"entry_vwap": 5640.0, "exit_vwap": 5642.0,
                            "horizon_s": 10},
        TARGET_QF008: {"entry_vwap": 5640.0, "exit_vwap": 5642.0,
                       "horizon_s": 10, "candidate_side": -1}}}
    shadow = shadow_inference(models, [rec], outcomes=outcomes,
                              allow_fixture=True)
    check(shadow["models"]["obs"]["posterior_calibration"]
          ["positive_rate"] == 1.0, "obs_y1_preco_subiu")
    check(shadow["models"]["bits"]["posterior_calibration"]
          ["positive_rate"] == 0.0, "bits_y0_lado_venda_errou")
    check(shadow["models"]["bits"]["candidates_by_cut_reported_only"]
          ["0.75"] == 1, "bits_so_p_ge_cut")
    check(shadow["prediction_log"][0]["logged_before_outcome"] is True
          and shadow["orders_sent"] == 0, "log_antes_desfecho_sem_ordem")
    # p baixo QF008 nao vira entrada contraria
    rec_low = dict(rec, key="s|33310", bin=33310,
                   features={"obs": [1.0] + [0.0] * 20,
                             "bits": [1.0, 0, 0, -1]})
    low = shadow_inference(models, [rec_low], allow_fixture=True)
    check(low["models"]["bits"]["candidates_by_cut_reported_only"]
          ["0.60"] == 0, "bits_p_baixo_nao_contrario")
    check(low["models"]["obs"]["candidates_by_cut_reported_only"]
          ["0.60"] == 1, "obs_short_p_baixo")
    # desfecho antigo sem alvo recusado
    try:
        shadow_inference(models, [rec], allow_fixture=True,
                         outcomes={"s|33300": {"y": 1,
                                               "markout_brl": 5.0}})
        check(False, "desfecho_sem_alvo_recusado")
    except ValueError:
        check(True, "desfecho_sem_alvo_recusado")
    # markout por corte com custos: long +2pts WDO = 20-2.40-5=12.60
    mk = shadow["models"]["obs"]["markout_by_cut"]["cut_0.60_slip_1"]
    check(mk["events"] == 1 and abs(mk["net_brl"] - 12.60) < 1e-9,
          "markout_corte_custos")
    try:
        load_pinned_model(obs, "0" * 64, allow_fixture=True)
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
    _runner_self_test(check, models)
    print("qf_mt5_calibration_shadow self-test: %d/%d OK"
          % (len(checks), len(checks)))
    return 0


def _runner_self_test(check, models):
    """Runner com MT5 falso: janela fechada, dedupe, log antes."""
    from datetime import datetime, timezone
    base = int(datetime(2026, 12, 16, 9, 15,
                        tzinfo=timezone.utc).timestamp())

    def tick(sec, last, qty, flags):
        return {"time": base + sec, "bid": last - 0.5, "ask": last + 0.5,
                "last": last, "volume": qty, "time_msc":
                (base + sec) * 1000, "flags": flags,
                "volume_real": float(qty)}
    # flags: LAST|VOLUME|BUY=8|16|32=56 (+0x500 unknown historico)
    buy = 56 | 0x500
    mini_ticks = [tick(s, 5640.0 + s * 0.0, 300, buy)
                  for s in range(0, 200)]
    full_ticks = [tick(s, 5640.0, 100, buy) for s in range(0, 200)]

    class FakeMT5:
        COPY_TICKS_ALL = 0
        ACCOUNT_TRADE_MODE_DEMO = 0

        def account_info(self):
            return type("A", (), {"trade_mode": 0,
                                  "server": "ClearInvestimentos-DEMO",
                                  "trade_allowed": True,
                                  "trade_expert": True})()

        def terminal_info(self):
            return type("T", (), {"trade_allowed": True,
                                  "tradeapi_disabled": False})()

        def copy_ticks_range(self, symbol, frm, to, flags):
            src = mini_ticks if symbol == "WDOF27" else full_ticks
            return [t for t in src if frm <= t["time"] < to]
    runner = Mt5ShadowRunner(
        FakeMT5(), models, mini="WDOF27", full="DOLF27",
        session_date="2026-12-16", shift_seconds=0,
        hypothesis="rotulo_bruto_fixture", allow_fixture=True)
    out1 = runner.poll(from_epoch=base, to_epoch=base + 120)
    check(out1["prediction_log_entries"] > 0, "runner_log_previsao")
    check(runner.outcomes == {} or all(
        runner.prediction_log[i]["logged_before_outcome"]
        for i in range(len(runner.prediction_log))),
        "runner_log_antes_desfecho")
    n_log = len(runner.prediction_log)
    runner.poll(from_epoch=base, to_epoch=base + 120)  # sobreposto
    check(len(runner.prediction_log) == n_log, "runner_dedupe_bin")
    runner.poll(from_epoch=base + 120, to_epoch=base + 200)
    rep = runner.report()
    check(rep["orders_sent"] == 0 and rep["runner"]["polls"] == 3
          and rep["runner"]["heartbeat"], "runner_heartbeat_sem_ordem")
    check(len(runner.outcomes) > 0, "runner_desfecho_anexado_depois")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--shadow-json",
                    help="JSON {models:{nome:{manifest,pin}},records,"
                         "outcomes por alvo}")
    ap.add_argument("--allow-fixture", action="store_true",
                    help="somente teste explicito; padrao recusa fixture")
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
                               outcomes=payload.get("outcomes"),
                               allow_fixture=args.allow_fixture)
        text = json.dumps(out, indent=2, ensure_ascii=False)
        if args.output:
            with open(args.output, "w") as fh:
                fh.write(text)
        print(text)
        return 0
    ap.error("use --self-test ou --shadow-json")


if __name__ == "__main__":
    raise SystemExit(main())
