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

v7 (Chat 7752930826): journal registra tambem o VETOR de features,
arm e source=MT5 em cada prediction/abstention (antes so o hash),
para o adaptador qf_mt5_journal_adapter.py formar o dataset MT5
proprio do ciclo de aprendizado; outcome carrega contrato/source.
Sem isso nao ha experiencia reaproveitavel, so hash.
"""
import argparse, hashlib, json, math, os, struct, time
from collections import Counter
from datetime import datetime, timezone

VERSION = "qf-mt5-calibration-shadow-v10"
DEFAULT_POLL_INTERVAL_S = 0.2  # margem de 1s entre k+10 e k+11
CUTS = (0.60, 0.65, 0.70, 0.75)
FEES = {"WIN": 1.00, "WDO": 2.40}
SCHEMAS = ("qf-mt5-observable-rf-v1", "qf008-rf-classifier-v1")


def _canonical_sha256(obj):
    return hashlib.sha256(json.dumps(
        obj, sort_keys=True, separators=(",", ":"),
        ensure_ascii=False).encode()).hexdigest()


def _iso_utc(epoch):
    return datetime.fromtimestamp(epoch, tz=timezone.utc).isoformat()


try:
    from zoneinfo import ZoneInfo
except Exception:  # pragma: no cover
    ZoneInfo = None

TZ_SAO_PAULO = "America/Sao_Paulo"      # B3, UTC-3 (sem horario de verao)
TZ_PORTO_VELHO = "America/Porto_Velho"  # Rondonia, UTC-4
SESSION_START_S = 9 * 3600 + 15 * 60    # 09:15 America/Sao_Paulo
SESSION_END_S = 14 * 3600               # 14:00 America/Sao_Paulo (exclusivo)


def _tz(name):
    if ZoneInfo is not None:
        return ZoneInfo(name)
    from datetime import timedelta
    return timezone(timedelta(hours=-3 if name == TZ_SAO_PAULO else -4))


def convert_epoch(epoch):
    """Epoch UTC -> rotulos aware UTC/SP/RO (Chat 7747057198).

    Interno e sempre epoch UTC; sessao de negociacao em
    America/Sao_Paulo; relatorio ao Dejair em America/Porto_Velho
    (1h a menos que SP). Nenhum offset e aplicado duas vezes: a
    conversao parte do epoch, nunca de um rotulo ja convertido.
    """
    dt = datetime.fromtimestamp(epoch, tz=timezone.utc)
    return {"epoch_utc": epoch, "utc": dt.isoformat(),
            "america_sao_paulo": dt.astimezone(
                _tz(TZ_SAO_PAULO)).isoformat(),
            "america_porto_velho": dt.astimezone(
                _tz(TZ_PORTO_VELHO)).isoformat()}


def session_window(session_date, shift_seconds=0):
    """Janela [09:15,14:00) SP da sessao em epoch bruto declarado.

    Semantica unica replay/live: segundo de sessao sec corresponde
    ao epoch bruto base+sec-shift (shift = hipotese declarada do
    rotulo do provedor; 0 = rotulo ja e o segundo de sessao).
    Retorna limites brutos + rotulos UTC/SP/RO dos limites quando
    shift=0 (epoch = UTC real do rotulo SP menos 3h de fuso sao
    tratados por convert_epoch a partir do epoch UTC real).
    """
    base = datetime.strptime(session_date, "%Y-%m-%d").replace(
        tzinfo=_tz(TZ_SAO_PAULO)).timestamp()
    start = base + SESSION_START_S - shift_seconds
    end = base + SESSION_END_S - shift_seconds
    return {"session_date": session_date,
            "shift_seconds": shift_seconds,
            "start_second": SESSION_START_S, "end_second": SESSION_END_S,
            "start_epoch_raw": start, "end_epoch_raw": end,
            "end_exclusive": True,
            "start_labels_if_epoch_utc": convert_epoch(start),
            "end_labels_if_epoch_utc": convert_epoch(end)}


def session_second_of(epoch, session_date, shift_seconds=0):
    """Segundo de sessao de um epoch bruto, ou None fora da sessao."""
    dt = datetime.fromtimestamp(epoch + shift_seconds,
                                tz=timezone.utc).astimezone(
                                    _tz(TZ_SAO_PAULO))
    if dt.date().isoformat() != session_date:
        return None
    return dt.hour * 3600 + dt.minute * 60 + dt.second


def funnel_diagnosis(funnel):
    """Primeiro estagio onde o fluxo parou (zero inferencias).

    Distingue falta de oportunidade de caminho de decisao nao
    alcancado (Chat 7748268822): ticks->aceitos->bins fechados->
    features->predict->journal/ack.
    """
    ticks = funnel.get("ticks") or {}
    received = sum(v.get("received", 0) for v in ticks.values())
    accepted = sum(v.get("accepted", 0) for v in ticks.values())
    bins = funnel.get("bins") or {}
    emitted = bins.get("emitted_cumulative", 0)
    feats = funnel.get("features") or {}
    built = sum(v.get("built", 0) for v in feats.values())
    pred = funnel.get("predict") or {}
    calls = sum(v.get("calls", 0) for v in pred.values())
    journal = funnel.get("journal") or {}
    acks = journal.get("acks", 0)
    stages = [("ticks_recebidos", received),
              ("ticks_aceitos", accepted),
              ("bins_emitidos", emitted),
              ("features_construidas", built),
              ("predict_calls", calls),
              ("journal_acks", acks)]
    for name, n in stages:
        if not n:
            return {"stopped_at": name, "counts": dict(stages),
                    "note": "zero neste estagio; nao e falta de "
                            "oportunidade sem auditar o anterior"}
    return {"stopped_at": None, "counts": dict(stages),
            "note": "funil alcancou journal/ack"}


def _vector_sha256(vec):
    if vec is None:
        return None
    return _canonical_sha256([float(v) for v in vec])


def _attr(obj, name):
    if obj is None:
        return None
    if isinstance(obj, dict):
        return obj.get(name)
    return getattr(obj, name, None)


def account_provenance(mt5):
    """Proveniencia da conexao p/ coleta READ-ONLY (Chat 7742900625).

    Dejair autorizou consultar dados em conta REAL ou DEMO: consulta
    copy_ticks_range nao e ordem. Permitidos: trade_mode DEMO/REAL
    com servidor identificado. Modo desconhecido/contest ou sem
    servidor = proveniencia desconhecida, fail-closed (falha de
    dados nao vira dado valido). Registra modo/servidor/fonte sem
    credenciais nem numero de conta (login so entra no hash de
    identidade). Sem superficie de ordem: este modulo nunca chama
    order_send/order_check nem ativa execucao; DEMO continua
    obrigatoria se um dia houver execucao em simulador (fora daqui).
    """
    account = mt5.account_info() if hasattr(mt5, "account_info") else None
    terminal = mt5.terminal_info() \
        if hasattr(mt5, "terminal_info") else None
    modes = {getattr(mt5, "ACCOUNT_TRADE_MODE_DEMO", 0): "demo",
             getattr(mt5, "ACCOUNT_TRADE_MODE_REAL", 2): "real"}
    trade_mode = _attr(account, "trade_mode")
    server = _attr(account, "server")
    mode = modes.get(trade_mode)
    allowed = mode in ("demo", "real") and isinstance(server, str) \
        and bool(server)
    identity = _canonical_sha256({
        "login": _attr(account, "login"), "server": server,
        "trade_mode": trade_mode}) if allowed else None
    return {
        "read_only_allowed": bool(allowed),
        "account_mode": mode if allowed else "unknown",
        "account_trade_mode": trade_mode,
        "account_server": server if isinstance(server, str) else None,
        "source": "mt5_terminal",
        "terminal_company": _attr(terminal, "company"),
        "terminal_name": _attr(terminal, "name"),
        "terminal_build": _attr(terminal, "build"),
        "terminal_connected": _attr(terminal, "connected"),
        "account_trade_allowed_observed": _attr(account,
                                                "trade_allowed"),
        "terminal_trade_allowed_observed": _attr(terminal,
                                                 "trade_allowed"),
        "execution_surface": "none_read_only",
        "order_permission": False,
        "credentials_recorded": False,
        "account_number_recorded": False,
        "connection_identity_sha256": identity,
    }


class ShadowJournal:
    """Journal append-only JSONL com hash-chain (Chat 7742674637).

    Cada entrada: seq, prev_hash, entry_hash (canonico do restante),
    type prediction|abstention|outcome|heartbeat, contrato, pin do
    modelo, alvo/horizonte/lado, hash do vetor, timestamps reais.
    Append com flush+fsync. Recuperacao: relê, verifica a cadeia;
    ultima linha parcial (crash no meio do append) e truncada e
    contada; corrupcao no meio = erro. Report le o journal, nunca
    re-prediz; reinicio nao re-prediz bin/modelo ja registrado.
    """

    def __init__(self, path):
        self.path = path
        self.count = 0
        self.last_hash = None
        self.header = None
        self._memory_entries = [] if not path else None
        self.recovered_partial_lines = 0
        if path and os.path.exists(path):
            good_bytes = 0
            with open(path, "rb") as fh:
                while True:
                    line = fh.readline()
                    if not line:
                        break
                    if not line.strip():
                        good_bytes = fh.tell()
                        continue
                    try:
                        entry = json.loads(line.decode())
                    except (ValueError, UnicodeDecodeError):
                        if fh.read().strip():
                            raise ValueError("journal_corrompido_meio")
                        self.recovered_partial_lines += 1
                        with open(path, "r+b") as out:
                            out.truncate(good_bytes)
                        break
                    self._verify(entry)
                    if self.count == 0:
                        self.header = entry
                    self.count += 1
                    self.last_hash = entry["entry_hash"]
                    good_bytes = fh.tell()
        self._fh = open(path, "ab") if path else None

    def _verify(self, entry):
        if entry.get("seq") != self.count or \
                entry.get("prev_hash") != self.last_hash:
            raise ValueError("journal_cadeia_divergente")
        body = {k: v for k, v in entry.items() if k != "entry_hash"}
        if _canonical_sha256(body) != entry.get("entry_hash"):
            raise ValueError("journal_hash_divergente")

    def append(self, entry):
        entry = dict(entry, seq=self.count, prev_hash=self.last_hash)
        entry["entry_hash"] = _canonical_sha256(entry)
        if self._fh is not None:
            self._fh.write((json.dumps(entry, ensure_ascii=False,
                                       sort_keys=True)
                            + "\n").encode("utf-8"))
            self._fh.flush()
            os.fsync(self._fh.fileno())
        if self.count == 0:
            self.header = entry
        self.count += 1
        self.last_hash = entry["entry_hash"]
        if self._memory_entries is not None:
            self._memory_entries.append(entry)
        return entry

    def iter_entries(self, start=0):
        if self._memory_entries is not None:
            for entry in self._memory_entries[start:]:
                yield entry
            return
        if not self.path or not os.path.exists(self.path):
            return
        with open(self.path, encoding="utf-8") as fh:
            for line in fh:
                if not line.strip():
                    continue
                entry = json.loads(line)
                if entry.get("seq", -1) >= start:
                    yield entry

    def read_from(self, start=0):
        return list(self.iter_entries(start))

    @property
    def entries(self):
        """Compatibilidade para relatórios/testes; não retém o journal em RAM."""
        return self.read_from(0)

    def ensure_header(self, header):
        """Cabecalho seq0 fixa sessao/contrato/pins (Chat 7742810843).

        Journal existente com cabecalho divergente (ou sem cabecalho)
        e recusado: nao misturar sessoes/modelos no mesmo arquivo.
        """
        if self.count == 0:
            return self.append(dict(header, type="header",
                                    version=VERSION))
        first = self.header
        if first.get("type") != "header":
            raise ValueError("journal_sem_cabecalho_v4")
        for field in ("session_date", "mini", "full", "asset",
                      "hypothesis", "shift_seconds", "prospective",
                      "model_pins"):
            if first.get(field) != header.get(field):
                raise ValueError("journal_cabecalho_divergente:" + field)
        return first

    def close(self):
        if self._fh is not None:
            self._fh.close()
            self._fh = None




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
OUTCOME_HORIZONS = (10, 30, 60, 120, 300)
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
    if asset not in ECONOMICS:
        raise ValueError("asset_ausente_ou_invalido_sem_default")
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
                     allow_fixture=False, prospective=False,
                     clock=None, journal=None, already_logged=None):
    """Inferencia SHADOW v4 (Chat 7742810843 / Galego 7742828051).

    Fronteira causal: features do bin [k,k+10) (history <= k), alvo
    comeca em k+11; margem de 1s. Timestamp de decisao medido APOS
    inferencia e persistencia (append+fsync do journal): a entrada
    nasce eligible=None e um ack prediction_persisted registra
    persisted_at/eligible; sem ack, eligible=None nunca e prospectivo.
    Sem journal, persisted_at = clock apos inferencia (memoria).
    Semantica por schema inalterada; outcomes retrospectivos =>
    logged_before_outcome=False.
    """
    clock = clock or time.time
    already = set(already_logged or ())
    loaded = {name: load_pinned_model(m, pin,
                                      allow_fixture=allow_fixture)
              for name, (m, pin) in models.items()}
    funnel = {"predict": {}, "journal": {"prediction_entries": 0,
              "abstention_entries": 0, "acks": 0}}
    per = {name: {"probabilities": [], "abstentions": Counter(),
                  "candidates_by_cut": {"%.2f" % c: 0 for c in CUTS},
                  "latency_ms": [], "rows": [], "late": 0,
                  "skipped_already_logged": 0} for name in loaded}
    prediction_log = []

    def log_entry(entry, target_start):
        """Append+fsync primeiro; so depois timestamp/elegibilidade."""
        stored = journal.append(entry) if journal is not None else entry
        persisted_at = clock()
        eligible = (persisted_at <= target_start
                    if target_start is not None else None)
        entry["persisted_at_epoch"] = persisted_at
        entry["persisted_at_utc"] = _iso_utc(persisted_at)
        entry["eligible"] = eligible
        entry["late"] = eligible is False
        entry["delay_vs_target_start_s"] = (
            persisted_at - target_start
            if target_start is not None else None)
        entry["decision_timestamp"] = persisted_at
        entry["logged_before_outcome"] = (
            outcomes is None and
            (entry.get("target_deadline_epoch") is None or
             persisted_at < entry["target_deadline_epoch"]))
        funnel["journal"][entry["type"] + "_entries"] += 1
        if journal is not None:
            funnel["journal"]["acks"] += 1
            journal.append({
                "type": "prediction_persisted", "model": entry["model"],
                "key": entry["key"], "ref_seq": stored["seq"],
                "ref_type": entry["type"],
                "persisted_at_epoch": persisted_at,
                "persisted_at_utc": entry["persisted_at_utc"],
                "eligible": eligible,
                "delay_vs_target_start_s":
                    entry["delay_vs_target_start_s"],
                "logged_before_outcome":
                    entry["logged_before_outcome"]})
        prediction_log.append(entry)
        return eligible

    for rec in records:
        for name, manifest in loaded.items():
            if (name, rec["key"]) in already:
                per[name]["skipped_already_logged"] += 1
                continue
            target = model_target(manifest)
            vec = (rec.get("features") or {}).get(name)
            target_start = rec.get("target_start_epoch")
            target_deadline = rec.get("target_deadline_epoch")
            side = None
            reason = None
            if vec is None:
                reason = "features_ausentes"
            elif target == TARGET_QF008:
                side = (rec.get("candidate_sides") or {}).get(
                    name, rec.get("candidate_side"))
                if side not in (1, -1):
                    reason = "lado_candidato_ausente"
            p = None
            if reason is None:
                funnel["predict"].setdefault(
                    name, {"calls": 0, "ok": 0, "errors": 0})
                funnel["predict"][name]["calls"] += 1
                t0 = time.perf_counter()
                try:
                    p = _predict(manifest, vec)
                except ValueError as exc:
                    funnel["predict"][name]["errors"] += 1
                    reason = str(exc)
                else:
                    funnel["predict"][name]["ok"] += 1
                    per[name]["latency_ms"].append(
                        (time.perf_counter() - t0) * 1000)
            inference_at = clock()  # apos inferencia, antes de persistir
            base = {"model": name, "key": rec["key"],
                    "session": rec.get("session"), "bin": rec.get("bin"),
                    "asset": manifest["asset"], "source": "MT5",
                    "arm": ("observable" if target == TARGET_OBSERVABLE
                            else manifest.get("arm")),
                    "features": list(vec) if vec is not None else None,
                    "contract": rec.get("contract"),
                    "mini": rec.get("mini"), "full": rec.get("full"),
                    "schema": manifest["schema"],
                    "model_pin": manifest["manifest_sha256"],
                    "target": target, "horizon_s": HORIZON_S,
                    "event_timestamp_epoch":
                        rec.get("event_timestamp_epoch"),
                    "feature_cutoff_epoch":
                        rec.get("feature_cutoff_epoch"),
                    "target_start_epoch": target_start,
                    "target_deadline_epoch": target_deadline,
                    "inference_completed_at_epoch": inference_at,
                    "inference_completed_at_utc": _iso_utc(inference_at),
                    "predicted_at_epoch": None,
                    "persisted_at_epoch": None,
                    "eligible": None, "late": False,
                    "delay_vs_target_start_s": None,
                    "vector_sha256": _vector_sha256(vec)
                    if vec is not None else None,
                    "quality": rec.get("quality"),
                    "prospective": bool(prospective),
                    "logged_before_outcome": None}
            if reason is not None:
                per[name]["abstentions"][reason] += 1
                log_entry(dict(base, type="abstention", reason=reason,
                               candidate_side=side, probability=None),
                          target_start)
                continue
            row = dict(base, type="prediction", probability=p,
                       candidate_side=side)
            eligible = log_entry(row, target_start)
            row["predicted_at_epoch"] = row["persisted_at_epoch"]
            row["predicted_at_utc"] = row["persisted_at_utc"]
            if eligible is False:
                per[name]["late"] += 1
            elif eligible is True:
                per[name]["probabilities"].append(p)
                for c in CUTS:
                    if target == TARGET_OBSERVABLE:
                        if p >= c or p <= 1 - c:
                            per[name]["candidates_by_cut"][
                                "%.2f" % c] += 1
                    elif p >= c:
                        per[name]["candidates_by_cut"]["%.2f" % c] += 1
            per[name]["rows"].append(row)
    out = {"version": VERSION, "mode": "shadow_only", "orders_sent": 0,
           "order_permission": False, "cut_selected": None,
           "prospective": bool(prospective),
           "records": len(records), "models": {},
           "funnel": funnel,
           "prediction_log": prediction_log}
    for name, manifest in loaded.items():
        d, target = per[name], model_target(manifest)
        probs = d["probabilities"]
        entry = {"schema": manifest["schema"], "target": target,
                 "asset": manifest["asset"],
                 "arm": manifest.get("arm"),
                 "training_cutoff": manifest.get("training_cutoff")
                 or manifest.get("artifact_cutoff"),
                 "inferences": len(probs),
                 "late_ineligible": d["late"],
                 "skipped_already_logged":
                     d["skipped_already_logged"],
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
                if row["eligible"] is not True:
                    continue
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
                    "posterior por alvo/lado, so elegiveis; nao fill, "
                    "nao antecipado; retrospectivo nao e prova "
                    "prospectiva")
        out["models"][name] = entry
    return out


def journal_report(entries):
    """Report SOMENTE do journal (sem re-predizer).

    Elegibilidade vem do ack prediction_persisted (timestamp apos
    inferencia+fsync); eligible=None (sem ack) NUNCA conta como
    prospectivo/elegivel (Chat 7742810843). Cabecalho fixa
    sessao/contrato/pins e e conferido contra as entradas.
    """
    header = entries[0] if entries and \
        entries[0].get("type") == "header" else None
    acks = {}
    for e in entries:
        if e.get("type") == "prediction_persisted":
            acks[e["ref_seq"]] = e
    preds, abst = [], []
    for e in entries:
        if e.get("type") in ("prediction", "abstention"):
            e = dict(e)
            ack = acks.get(e.get("seq"))
            if ack is not None:
                e["eligible"] = ack.get("eligible")
                e["persisted_at_epoch"] = ack.get("persisted_at_epoch")
                e["delay_vs_target_start_s"] = ack.get(
                    "delay_vs_target_start_s")
                e["logged_before_outcome"] = ack.get(
                    "logged_before_outcome")
            (preds if e["type"] == "prediction" else abst).append(e)
    outcomes, outcomes_h = {}, {}
    for e in entries:
        if e.get("type") == "outcome":
            h = e.get("horizon_s") or HORIZON_S
            outcomes_h.setdefault(e["key"], {}).setdefault(
                e["target"], {})[h] = e
            if h == HORIZON_S:
                outcomes.setdefault(e["key"], {})[e["target"]] = e
    models = {}
    unknown_total = 0
    for name in sorted({e["model"] for e in preds + abst}):
        rows = [e for e in preds if e["model"] == name]
        elig = [e for e in rows if e.get("eligible") is True]
        late = [e for e in rows if e.get("eligible") is False]
        unknown = [e for e in rows if e.get("eligible") is None]
        unknown_total += len(unknown)
        probs = [e["probability"] for e in elig]
        target = rows[0]["target"] if rows else None
        cand = {"%.2f" % c: 0 for c in CUTS}
        for e in elig:
            for c in CUTS:
                if target == TARGET_OBSERVABLE:
                    if e["probability"] >= c or \
                            e["probability"] <= 1 - c:
                        cand["%.2f" % c] += 1
                elif e["probability"] >= c:
                    cand["%.2f" % c] += 1
        delays = [e["delay_vs_target_start_s"] for e in elig
                  if e.get("delay_vs_target_start_s") is not None]
        entry = {"target": target,
                 "asset": rows[0].get("asset") if rows else None,
                 "inferences_eligible": len(elig),
                 "late_ineligible": len(late),
                 "eligibility_unknown": len(unknown),
                 "abstentions": dict(Counter(
                     e["reason"] for e in abst if e["model"] == name)),
                 "candidates_by_cut_reported_only": cand,
                 "decision_delay_vs_target_start_s": (
                     {"min": min(delays), "max": max(delays),
                      "mean": sum(delays) / len(delays),
                      "note": "persistido - inicio alvo; elegivel <= 0"}
                     if delays else None),
                 "probability_distribution": (
                     {"min": min(probs), "max": max(probs),
                      "mean": sum(probs) / len(probs)} if probs else None)}
        ys, ps, events, pending = [], [], [], Counter()
        for e in elig:
            oc = (outcomes.get(e["key"]) or {}).get(target)
            if oc is None:
                pending[target] += 1
                continue
            ys.append(outcome_y(target, oc["entry_vwap"],
                                oc["exit_vwap"], e.get("candidate_side")))
            ps.append(e["probability"])
            events.append((e, oc))
        entry["pending_outcomes_by_target"] = dict(pending)
        entry["outcomes_by_horizon"] = {
            str(h): sum(1 for e in elig
                        if h in ((outcomes_h.get(e["key"]) or {})
                                 .get(target) or {}))
            for h in OUTCOME_HORIZONS}
        entry["pending_outcomes_by_horizon"] = {
            str(h): len(elig) - entry["outcomes_by_horizon"][str(h)]
            for h in OUTCOME_HORIZONS}
        if ys:
            if entry["asset"] not in ECONOMICS:
                raise ValueError("asset_ausente_sem_default:" + name)
            entry["posterior_calibration"] = calibration_report(ys, ps)
            entry["posterior_outcomes"] = len(ys)
            entry["markout_by_cut"] = _markout_by_cut(
                {"asset": entry["asset"]}, target, events)
        models[name] = entry
    prospective = bool(header and header.get("prospective")
                       and unknown_total == 0)
    segments = []
    if header and header.get("account_mode"):
        segments.append({
            "segment": 1, "stage": "header",
            "account_mode": header.get("account_mode"),
            "account_server": header.get("account_server"),
            "connection_identity_sha256": header.get(
                "connection_identity_sha256")})
    for e in entries:
        if e.get("type") == "connection_provenance":
            cur = e.get("current") or {}
            segments.append({
                "segment": e.get("segment"), "stage": e.get("stage"),
                "at_epoch": e.get("at_epoch"),
                "account_mode": cur.get("account_mode"),
                "account_server": cur.get("account_server"),
                "connection_identity_sha256": cur.get(
                    "connection_identity_sha256")})
    type_counts = Counter(e.get("type") for e in entries)
    last_hb = next((e for e in reversed(entries)
                    if e.get("type") == "heartbeat"), None)
    journal_funnel = {
        "entries_by_type": dict(type_counts),
        "prediction_entries": type_counts.get("prediction", 0),
        "abstention_entries": type_counts.get("abstention", 0),
        "acks": type_counts.get("prediction_persisted", 0),
        "outcome_entries": type_counts.get("outcome", 0),
        "heartbeat_entries": type_counts.get("heartbeat", 0),
        "last_heartbeat_funnel": (last_hb or {}).get("funnel"),
        "last_heartbeat_counters": (last_hb or {}).get("counters")}
    return {"version": VERSION, "mode": "shadow_only",
            "source": "journal_sem_repredicao", "orders_sent": 0,
            "funnel": journal_funnel,
            "order_permission": False, "cut_selected": None,
            "prospective": prospective,
            "eligibility_unknown_total": unknown_total,
            "journal_header": ({k: header.get(k) for k in (
                "session_date", "mini", "full", "asset", "hypothesis",
                "shift_seconds", "prospective", "model_pins")}
                if header else None),
            "connection_segments": segments,
            "account_modes_observed": sorted(
                {x["account_mode"] for x in segments
                 if x.get("account_mode")}),
            "journal_entries": len(entries), "models": models}


def _markout_by_cut(manifest, target, events):
    """Markout liquido por corte/slippage, sem sobrepor [k+11,k+21)."""
    asset = manifest.get("asset")
    if asset not in ECONOMICS:
        raise ValueError("asset_ausente_sem_default")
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
    """Ligacao read-only MT5 -> shadow v5 (Chat 7742900625).

    - Coleta de dados permitida em conta REAL ou DEMO (decisao do
      titular): copy_ticks_range nao e ordem. Proveniencia
      (modo/servidor/fonte/identidade em hash, sem credenciais nem
      numero de conta) observada a cada poll/perna e apos
      initialize; mudanca de conexao segmenta o journal
      (connection_provenance) sem bloquear a leitura. Modo
      desconhecido/sem servidor = fail-closed.
    - Sem superficie de ordem em nenhum modo: nunca chama
      order_send/order_check, nao ativa execucao, nao troca conta.
    - copy_ticks_range None (erro, com last_error + reconexao via
      initialize e 1 retry) distinto de lista vazia (sem ticks).
    - Tick de outra sessao (data deslocada != session_date) contado
      e fora do buffer; contrato/modelo/asset/corte validados.
    - Bins 10s emitidos uma vez apos AMBOS os watermarks >= k+10
      (fechamento causal [k,k+10); alvo comeca k+11, margem 1s;
      ticks do alvo nunca entram nas features do bin).
    - Reconexao (initialize) em REAL nao e falha: registra
      proveniencia/segmento e segue a leitura; falha de dados
      (None apos retry) continua nao sendo dado valido.
    - Journal com cabecalho seq0 (sessao/contrato/pins); timestamp
      de decisao apos inferencia+fsync (ack no journal).
    - Desfecho: VWAP de entrada = segundo k+11 [k+11,k+12), saida =
      segundo k+21 [k+21,k+22) (treinador original prices[sec]);
      so congela com AMBOS os watermarks >= k+22 e precos presentes;
      bin de saida parcial fica PENDENTE por alvo, nunca parcial.
    - report() le o journal; nunca re-executa inferencia.
    Replay rotulado prospective=False. Sem ordens.
    """

    def __init__(self, mt5, models, *, mini, full, session_date,
                 shift_seconds, hypothesis, allow_fixture=False,
                 prospective=False, retention_s=900,
                 journal_path=None, clock=None,
                 poll_interval_s=DEFAULT_POLL_INTERVAL_S):
        from qf_mt5_shadow_link import validate_pair
        self.asset = validate_pair(mini, full)
        datetime.strptime(session_date, "%Y-%m-%d")
        self.mt5, self.models = mt5, models
        self.mini, self.full = mini, full
        self.session_date = session_date
        self.shift_seconds, self.hypothesis = shift_seconds, hypothesis
        self.allow_fixture, self.prospective = allow_fixture, prospective
        self.retention_s = retention_s
        self.clock = clock or time.time
        self.poll_interval_s = poll_interval_s
        if prospective and not 0 < poll_interval_s < 1.0:
            raise ValueError("polling_prospectivo_deve_caber_margem_1s")
        self.provenance = account_provenance(mt5)
        if not self.provenance["read_only_allowed"]:
            raise ValueError(
                "proveniencia_conta_desconhecida_fail_closed:"
                + str(self.provenance["account_mode"]))
        self.connection_segment = 1
        self.buffers = {mini: [], full: []}
        self.watermarks_msc = {mini: None, full: None}
        self.emitted_bins = set()
        self.records, self.outcomes = [], {}
        self.outcomes_by_horizon = {}  # key->target->h->outcome
        self.prediction_log = []
        self.heartbeat = {}
        self.counters = Counter()
        # Funil por estagio (Chat 7748268822): ticks recebidos ->
        # aceitos/rejeitados por motivo -> bins mini/cheio ->
        # bins fechados/emitidos -> features/candidatos por modelo
        # -> predict -> journal/ack. Snapshot de bins/qualidade do
        # ultimo build + contadores cumulativos de emissao.
        self.funnel = {
            "ticks": {sym: {"received": 0, "accepted": 0,
                            "rejected": Counter(),
                            "duplicates_discarded": 0,
                            "same_ms_new_accepted": 0,
                            "buffered": 0}
                      for sym in (mini, full)},
            "bins": {"snapshot_mini": 0, "snapshot_full": 0,
                     "snapshot_paired": 0, "candidates_snapshot": 0,
                     "emitted_cumulative": 0,
                     "already_emitted_skipped": 0,
                     "not_closed_watermark": 0,
                     "watermark_second_mini": None,
                     "watermark_second_full": None},
            "features": {name: {"built": 0, "missing": 0,
                                "candidate_side_present": 0}
                         for name in models},
            "predict": {}, "journal": {"prediction_entries": 0,
                                       "abstention_entries": 0,
                                       "acks": 0, "outcome_entries": 0,
                                       "heartbeat_entries": 0},
            "last_build_quality": None,
            # Operational wall-clock window is always real B3 time.  The
            # provider query window may be shifted by the declared feed-label
            # hypothesis and must never be used as a process stop deadline.
            "session_window": session_window(session_date, 0),
            "provider_query_window": session_window(session_date,
                                                    shift_seconds)}
        self.polls = 0
        self.pending_outcomes = {}
        for name, (manifest, pin) in models.items():
            load_pinned_model(manifest, pin, allow_fixture=allow_fixture)
            if manifest.get("asset") != self.asset:
                raise ValueError("modelo_asset_divergente:" + name)
            cutoff = manifest.get("training_cutoff") or \
                manifest.get("artifact_cutoff")
            if cutoff and str(cutoff)[:10] >= session_date:
                raise ValueError("corte_treino_nao_anterior_sessao:"
                                 + name)
        self.journal = ShadowJournal(journal_path) if journal_path \
            else ShadowJournal(None)
        self.journal.ensure_header({
            "session_date": session_date, "mini": mini, "full": full,
            "asset": self.asset, "hypothesis": hypothesis,
            "shift_seconds": shift_seconds,
            "prospective": bool(prospective),
            "poll_interval_s": poll_interval_s,
            "connection_identity_sha256": self.provenance[
                "connection_identity_sha256"],
            "account_mode": self.provenance["account_mode"],
            "account_server": self.provenance["account_server"],
            "connection_source": self.provenance["source"],
            "execution_surface": "none_read_only",
            "model_pins": {name: pin for name, (_m, pin)
                           in sorted(models.items())},
            "created_at_epoch": self.clock()})
        self._recover()
        self._observe_connection("inicio")

    def _observe_connection(self, stage):
        """Registra modo/servidor/fonte; mudanca segmenta (v5).

        REAL/DEMO permitem leitura; so proveniencia desconhecida
        bloqueia. Sem credenciais/numero de conta no journal.
        """
        current = account_provenance(self.mt5)
        if not current["read_only_allowed"]:
            self.counters["provenance_unknown_" + stage] += 1
            raise ValueError(
                "proveniencia_conta_desconhecida_fail_closed:"
                + stage)
        previous = self.provenance
        if current["connection_identity_sha256"] == \
                previous["connection_identity_sha256"]:
            self.provenance = current
            return current
        self.connection_segment += 1
        self.counters["connection_changes"] += 1
        self.counters["connection_change_to_"
                      + current["account_mode"]] += 1
        self.journal.append({
            "type": "connection_provenance", "stage": stage,
            "segment": self.connection_segment,
            "at_epoch": self.clock(),
            "at_utc": _iso_utc(self.clock()),
            "previous": {k: previous.get(k) for k in (
                "account_mode", "account_server", "source",
                "connection_identity_sha256")},
            "current": {k: current.get(k) for k in (
                "account_mode", "account_server", "source",
                "terminal_company", "terminal_build",
                "connection_identity_sha256",
                "execution_surface", "order_permission",
                "credentials_recorded", "account_number_recorded")},
            "note": "mudanca de conexao segmentada; verificar "
                    "cobertura/latencia/paridade do novo feed; "
                    "leitura read-only, sem ordens"})
        self.provenance = current
        return current

    def _recover(self):
        """Reinicio: bins/modelos do journal nao sao re-preditos."""
        self.counters["journal_recovered_entries"] = \
            self.journal.count
        self.counters["journal_recovered_partial_lines"] = \
            self.journal.recovered_partial_lines
        sides = {}
        for e in self.journal.iter_entries():
            if e.get("type") in ("prediction", "abstention"):
                self.prediction_log.append(e)
                if e.get("session") == self.session_date and \
                        e.get("bin") is not None:
                    self.emitted_bins.add(e["bin"])
                if e.get("candidate_side") in (1, -1):
                    sides.setdefault(e["key"], {})[e["model"]] = \
                        e["candidate_side"]
            elif e.get("type") == "outcome":
                h = e.get("horizon_s") or HORIZON_S
                self.outcomes_by_horizon.setdefault(
                    e["key"], {}).setdefault(e["target"], {})[h] = e
                if h == HORIZON_S:
                    self.outcomes.setdefault(e["key"], {})[
                        e["target"]] = e
        for e in self.journal.iter_entries():
            if e.get("type") == "connection_provenance":
                self.connection_segment = max(
                    self.connection_segment, e.get("segment") or 1)
                cur = e.get("current") or {}
                if cur.get("connection_identity_sha256"):
                    # identidade anterior conhecida sem login: se a
                    # atual difere, _observe_connection segmenta
                    self.provenance = dict(
                        self.provenance,
                        account_mode=cur.get("account_mode"),
                        account_server=cur.get("account_server"),
                        connection_identity_sha256=cur[
                            "connection_identity_sha256"])
        for key in {e["key"] for e in self.prediction_log}:
            session, _, k = key.partition("|")
            if session == self.session_date and k.isdigit():
                self.records.append({
                    "key": key, "session": session, "bin": int(k),
                    "candidate_sides": sides.get(key, {}),
                    "recovered_from_journal": True})

    def _already_logged(self):
        return {(e["model"], e["key"]) for e in self.prediction_log}

    def _beat(self, stage):
        self.heartbeat[stage] = self.clock()

    @staticmethod
    def _rows(raw):
        rows = []
        for r in raw:
            if isinstance(r, dict):
                rows.append(r)
            else:
                rows.append({f: (r[f].item() if hasattr(r[f], "item")
                                 else r[f]) for f in
                             ("time", "bid", "ask", "last", "volume",
                              "time_msc", "flags", "volume_real")})
        return rows

    def _session_epoch(self, sec):
        """Epoch UTC real do segundo de sessao.

        Galego 7810626386: base ja e meia-noite America/Sao_Paulo,
        logo base+sec e o instante UTC real comparado com ack/
        freshness. O shift do rotulo bruto do feed NAO entra aqui;
        ele so desloca limites brutos de consulta (session_window)
        e a leitura dos ticks. Subtrair shift aqui atrasava
        event/cutoff/target/deadline em shift_seconds (10800 s).
        """
        base = datetime.strptime(self.session_date, "%Y-%m-%d") \
            .replace(tzinfo=_tz(TZ_SAO_PAULO)).timestamp()
        return base + sec

    def _ingest(self, symbol, rows):
        # Dedupe por MULTISET em overlap: copias identicas legitimas
        # contam; repeticao da mesma consulta descarta exatamente as
        # copias ja bufferizadas, excedente identico novo entra.
        # Tick novo no mesmo ms do watermark entra (so < wm e tardio).
        ft = self.funnel["ticks"][symbol]
        seen = Counter(self._key(r) for r in self.buffers[symbol])
        batch = Counter()
        for r in rows:
            ft["received"] += 1
            dt = datetime.fromtimestamp(r["time"] + self.shift_seconds,
                                        tz=timezone.utc).astimezone(
                                            _tz(TZ_SAO_PAULO))
            if dt.date().isoformat() != self.session_date:
                self.counters["wrong_session_ticks"] += 1
                ft["rejected"]["wrong_session"] += 1
                continue
            key = self._key(r)
            batch[key] += 1
            if batch[key] <= seen[key]:
                self.counters["duplicates_discarded"] += 1
                ft["duplicates_discarded"] += 1
                ft["rejected"]["duplicate_overlap"] += 1
                continue
            wm = self.watermarks_msc[symbol]
            if wm is not None and r["time_msc"] < wm:
                self.counters["late_ticks"] += 1
                ft["rejected"]["late_before_watermark"] += 1
                continue
            if wm is not None and r["time_msc"] == wm:
                ft["same_ms_new_accepted"] += 1
            self.buffers[symbol].append(r)
            ft["accepted"] += 1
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
        ft["buffered"] = len(self.buffers[symbol])

    @staticmethod
    def _key(r):
        return (r["time_msc"], r["bid"], r["ask"], r["last"],
                r["volume"], r["volume_real"], r["flags"])

    def _session_second(self, symbol):
        wm = self.watermarks_msc[symbol]
        if wm is None:
            return None
        dt = datetime.fromtimestamp(wm // 1000 + self.shift_seconds,
                                    tz=timezone.utc).astimezone(
                                        _tz(TZ_SAO_PAULO))
        if dt.date().isoformat() != self.session_date:
            return None
        return dt.hour * 3600 + dt.minute * 60 + dt.second

    def _proven_session_second(self, symbol):
        """Session second closed by independent coverage, not a fake tick."""
        cutoff = getattr(self, "proven_closed_until_msc", {}).get(symbol)
        if cutoff is None:
            return None
        dt = datetime.fromtimestamp(cutoff / 1000, tz=timezone.utc).astimezone(
            _tz(TZ_SAO_PAULO))
        if dt.date().isoformat() != self.session_date:
            return None
        return dt.hour * 3600 + dt.minute * 60 + dt.second

    def _copy(self, symbol, from_epoch, to_epoch):
        flag_all = getattr(self.mt5, "COPY_TICKS_ALL", 0)
        raw = self.mt5.copy_ticks_range(symbol, from_epoch, to_epoch,
                                        flag_all)
        if raw is None:
            self.counters["mt5_none_errors"] += 1
            err = None
            if hasattr(self.mt5, "last_error"):
                try:
                    err = self.mt5.last_error()
                except Exception:
                    err = "last_error_indisponivel"
            self.counters["mt5_last_error_" + str(err)] += 1
            if hasattr(self.mt5, "initialize"):
                self.counters["mt5_reconnect_attempts"] += 1
                try:
                    ok = self.mt5.initialize()
                except Exception:
                    ok = False
                if ok:
                    # Apos initialize: REAL/DEMO permitem leitura;
                    # registra proveniencia/segmento antes do retry.
                    self._observe_connection("apos_initialize")
                    self.counters["mt5_reconnected"] += 1
                    raw = self.mt5.copy_ticks_range(
                        symbol, from_epoch, to_epoch, flag_all)
            if raw is None:
                self.counters["mt5_none_after_reconnect"] += 1
                return []
        rows = self._rows(raw)
        if not rows:
            self.counters["mt5_empty_" + symbol] += 1
        return rows

    def poll(self, *, from_epoch, to_epoch):
        self._observe_connection("inicio_poll")
        self.polls += 1
        self._beat("coletor")
        for symbol in (self.mini, self.full):
            self._observe_connection("antes_perna_" + symbol)
            self._ingest(symbol, self._copy(symbol, from_epoch,
                                            to_epoch))
        self._beat("ingestao")
        records = self._closed_bin_records()
        self._beat("features")
        if records:
            result = shadow_inference(
                self.models, records, allow_fixture=self.allow_fixture,
                prospective=self.prospective, clock=self.clock,
                journal=self.journal,
                already_logged=self._already_logged())
            self.prediction_log.extend(result["prediction_log"])
            for _name, _d in result["funnel"]["predict"].items():
                _agg = self.funnel["predict"].setdefault(
                    _name, {"calls": 0, "ok": 0, "errors": 0})
                for _k in _agg:
                    _agg[_k] += _d.get(_k, 0)
            for _k in ("prediction_entries", "abstention_entries",
                       "acks"):
                self.funnel["journal"][_k] += \
                    result["funnel"]["journal"].get(_k, 0)
            self.records.extend(records)
            self.counters["bins_emitted"] += len(records)
            self.counters["late_predictions"] += sum(
                m["late_ineligible"] for m in result["models"].values())
        self._beat("inferencia")
        self._attach_outcomes()
        self._beat("desfecho")
        self.funnel["journal"]["outcome_entries"] = sum(
            len(hs) for v in self.outcomes_by_horizon.values()
            for hs in v.values())
        self.funnel["journal"]["heartbeat_entries"] += 1
        snapshot = self._funnel_snapshot()
        heartbeat_funnel = {
            "ticks": {
                sym: {
                    "received": row.get("received", 0),
                    "accepted": row.get("accepted", 0),
                    "rejected": dict(row.get("rejected", {})),
                    "buffered": row.get("buffered", 0),
                } for sym, row in snapshot["ticks"].items()
            },
            "bins": dict(snapshot["bins"]),
            "features": {
                name: dict(row)
                for name, row in snapshot["features"].items()
            },
            "predict": {
                name: dict(row)
                for name, row in snapshot["predict"].items()
            },
            "journal": dict(snapshot["journal"]),
            "session_window": snapshot["session_window"],
            "provider_query_window": snapshot.get("provider_query_window"),
        }
        if "coverage" in snapshot:
            coverage = snapshot["coverage"]
            heartbeat_funnel["coverage"] = {
                k: v for k, v in coverage.items() if k != "recent"
            }
        if "precheck" in snapshot:
            precheck = snapshot["precheck"]
            heartbeat_funnel["precheck"] = {
                k: v for k, v in precheck.items()
                if k not in ("recent", "latest", "cutoff_attempts")
            }
            heartbeat_funnel["precheck"]["cutoff_attempts_tracked"] = \
                len(precheck.get("cutoff_attempts", {}))
        pending_reasons = Counter(
            reason for values in self.pending_outcomes.values()
            for reason in values.values())
        self.journal.append({
            "type": "heartbeat", "poll": self.polls,
            "funnel": heartbeat_funnel,
            "funnel_diagnosis": funnel_diagnosis(snapshot),
            "at_epoch": self.clock(),
            "connection_segment": self.connection_segment,
            "account_mode": self.provenance["account_mode"],
            "account_server": self.provenance["account_server"],
            "watermarks_msc": dict(self.watermarks_msc),
            "counters": dict(self.counters),
            "pending_outcomes_total": sum(pending_reasons.values()),
            "pending_outcomes_by_reason": dict(pending_reasons)})
        return {"poll": self.polls, "watermarks_msc":
                dict(self.watermarks_msc),
                "heartbeat": dict(self.heartbeat),
                "counters": dict(self.counters),
                "funnel": self._funnel_snapshot(),
                "funnel_diagnosis": funnel_diagnosis(
                    self._funnel_snapshot()),
                "prediction_log_entries": len(self.prediction_log),
                "outcomes_attached": sum(
                    len(hs) for v in self.outcomes_by_horizon.values()
                    for hs in v.values()),
                "outcomes_by_horizon": {
                    str(h): sum(1 for v in
                                self.outcomes_by_horizon.values()
                                for hs in v.values() if h in hs)
                    for h in OUTCOME_HORIZONS},
                "pending_outcomes": {k: dict(v) for k, v in
                                     self.pending_outcomes.items()},
                "connection_segment": self.connection_segment,
                "account_mode": self.provenance["account_mode"],
                "account_server": self.provenance["account_server"],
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
        proven_mini = self._proven_session_second(self.mini)
        proven_full = self._proven_session_second(self.full)
        if proven_mini is not None:
            sec_mini = max(sec_mini if sec_mini is not None else -1,
                           proven_mini)
        if proven_full is not None:
            sec_full = max(sec_full if sec_full is not None else -1,
                           proven_full)
        fb = self.funnel["bins"]
        fb["watermark_second_mini"] = sec_mini
        fb["watermark_second_full"] = sec_full
        fb["proven_closed_second_mini"] = proven_mini
        fb["proven_closed_second_full"] = proven_full
        if sec_mini is None or sec_full is None:
            fb["blocked_reason"] = (
                "watermark_ausente_mini" if sec_mini is None
                else "watermark_ausente_full")
            return []
        fb.pop("blocked_reason", None)
        watermark_sec = min(sec_mini, sec_full)
        obs_mini, obs_full, prof_mini, prof_full = self._build()
        cand = candidates(prof_mini["bins"])
        fb["snapshot_mini"] = len(obs_mini["bins"])
        fb["snapshot_full"] = len(obs_full["bins"])
        fb["snapshot_paired"] = len(set(obs_mini["bins"])
                                    & set(obs_full["bins"]))
        fb["snapshot_profile_mini"] = len(prof_mini["bins"])
        fb["snapshot_profile_full"] = len(prof_full["bins"])
        fb["candidates_snapshot"] = len(cand)
        self.funnel["last_build_quality"] = {
            "observable_mini": obs_mini["quality"],
            "observable_full": obs_full["quality"],
            "profile_mini": prof_mini["quality"],
            "profile_full": prof_full["quality"],
            "profile_mini_rejected_by_reason":
                prof_mini.get("structural_rejected_by_reason"),
            "profile_full_rejected_by_reason":
                prof_full.get("structural_rejected_by_reason")}
        records = []
        for k in sorted(obs_mini["bins"]):
            if k in self.emitted_bins:
                fb["already_emitted_skipped"] += 1
                continue
            if watermark_sec < k + 10:
                fb["not_closed_watermark"] += 1
                continue
            self.emitted_bins.add(k)
            fb["emitted_cumulative"] += 1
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
            for _name in self.models:
                ff = self.funnel["features"][_name]
                if features.get(_name) is None:
                    ff["missing"] += 1
                else:
                    ff["built"] += 1
                if _name in sides:
                    ff["candidate_side_present"] += 1
            warm = [d for d in (10, 20, 30, 60)
                    if k - d in obs_mini["bins"]]
            records.append({
                "key": "%s|%d" % (self.session_date, k),
                "session": self.session_date, "bin": k,
                "asset": self.asset, "contract": self.mini,
                "mini": self.mini, "full": self.full,
                "features": features, "candidate_sides": sides,
                "event_timestamp_epoch": self._session_epoch(k + 10),
                "feature_cutoff_epoch": self._session_epoch(k + 10),
                "target_start_epoch": self._session_epoch(k + 11),
                "target_deadline_epoch": self._session_epoch(k + 22),
                "quality": {
                    "warmup_bins_present": warm,
                    "warmup_complete": all(
                        d in warm for d in (10, 20, 30)),
                    "hypothesis": self.hypothesis,
                    "unknown_flags_mini":
                        obs_mini["unknown_flags_histogram"],
                    "quality_mini": obs_mini["quality"],
                    "quality_full": obs_full["quality"]}})
        return records

    def _attach_outcomes(self):
        """Maturacao REAL por horizonte (Chat 7753101967): cada
        h em 10/30/60/120/300 tem outcome proprio, entrada segundo
        k+11, saida segundo k+11+h, so fecha com AMBOS watermarks
        >= k+12+h e precos presentes; label de um horizonte nunca
        e replicado para outro. Pendente por alvo/horizonte."""
        sec_mini = self._session_second(self.mini)
        sec_full = self._session_second(self.full)
        self.pending_outcomes = {}
        if sec_mini is None or sec_full is None:
            return
        obs_mini, _of, prof_mini, _pf = self._build()
        for rec in self.records:
            k = rec["bin"]
            for target, prices in (
                    (TARGET_OBSERVABLE, obs_mini["prices"]),
                    (TARGET_QF008, prof_mini["prices"])):
                for h in OUTCOME_HORIZONS:
                    done = (self.outcomes_by_horizon.get(rec["key"])
                            or {}).get(target) or {}
                    if h in done:
                        continue
                    exit_sec = k + 11 + h
                    pend_key = f"{target}|h{h}"
                    if sec_mini < exit_sec + 1 or \
                            sec_full < exit_sec + 1:
                        reason = ("bin_saida_parcial_watermark_mini"
                                  if sec_mini < exit_sec + 1 else
                                  "bin_saida_parcial_watermark_full")
                        self.pending_outcomes.setdefault(
                            rec["key"], {})[pend_key] = reason
                        continue
                    if k + 11 not in prices or exit_sec not in prices:
                        self.pending_outcomes.setdefault(
                            rec["key"], {})[pend_key] = (
                            "preco_entrada_ausente"
                            if k + 11 not in prices
                            else "preco_saida_ausente")
                        continue
                    entry = prices[k + 11][0] / prices[k + 11][1]
                    exit_ = prices[exit_sec][0] / prices[exit_sec][1]
                    sides = rec.get("candidate_sides") or {}
                    oc = {"type": "outcome", "key": rec["key"],
                          "session": self.session_date, "bin": k,
                          "asset": self.asset, "contract": self.mini,
                          "mini": self.mini, "full": self.full,
                          "source": "MT5",
                          "target": target, "horizon_s": h,
                          "entry_vwap": entry, "exit_vwap": exit_,
                          "entry_second": k + 11,
                          "exit_second": exit_sec,
                          "candidate_side": (
                              next(iter(sides.values()))
                              if sides else None),
                          "attached_at_epoch": self.clock(),
                          "attached_at_utc": _iso_utc(self.clock())}
                    self.journal.append(oc)
                    self.outcomes_by_horizon.setdefault(
                        rec["key"], {}).setdefault(target, {})[h] = oc
                    if h == HORIZON_S:
                        self.outcomes.setdefault(
                            rec["key"], {})[target] = oc

    def _funnel_snapshot(self):
        snap = {"ticks": {}, "bins": dict(self.funnel["bins"]),
                "features": {k: dict(v) for k, v in
                             self.funnel["features"].items()},
                "predict": {k: dict(v) for k, v in
                            self.funnel["predict"].items()},
                "journal": dict(self.funnel["journal"]),
                "last_build_quality":
                    self.funnel["last_build_quality"],
                "session_window": self.funnel["session_window"],
                "provider_query_window":
                    self.funnel["provider_query_window"]}
        if "coverage" in self.funnel:
            coverage = self.funnel["coverage"]
            snap["coverage"] = dict(
                coverage,
                blocked_by_reason=dict(coverage.get("blocked_by_reason", {})))
        if "precheck" in self.funnel:
            precheck = self.funnel["precheck"]
            snap["precheck"] = dict(
                precheck,
                by_status=dict(precheck.get("by_status", {})),
                by_reason=dict(precheck.get("by_reason", {})),
                cutoff_attempts=dict(precheck.get("cutoff_attempts", {})),
                recent=[dict(x) for x in precheck.get("recent", [])],
                latest=dict(precheck["latest"])
                    if precheck.get("latest") else None)
        for sym, ft in self.funnel["ticks"].items():
            snap["ticks"][sym] = dict(
                ft, rejected=dict(ft["rejected"]),
                buffered=len(self.buffers[sym]))
        return snap

    def report(self):
        """Report do journal, SEM re-predizer (Chat 7742674637)."""
        result = journal_report(self.journal.entries)
        result["runner"] = {
            "mini": self.mini, "full": self.full,
            "session_date": self.session_date,
            "hypothesis": self.hypothesis,
            "provenance": self.provenance,
            "connection_segment": self.connection_segment,
            "polls": self.polls,
            "watermarks_msc": dict(self.watermarks_msc),
            "heartbeat": dict(self.heartbeat),
            "counters": dict(self.counters),
            "funnel": self._funnel_snapshot(),
            "funnel_diagnosis": funnel_diagnosis(
                self._funnel_snapshot()),
            "pending_outcomes": {k: dict(v) for k, v in
                                 self.pending_outcomes.items()},
            "journal_path": self.journal.path,
            "prospective": self.prospective}
        result["prospective_declared"] = self.prospective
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
           "event_timestamp_epoch": 33310,
           "feature_cutoff_epoch": 33310,
           "target_start_epoch": 33311,
           "target_deadline_epoch": 33322,
           "features": {"obs": vec_obs, "bits": [0.0, 0, 0, -1]},
           "candidate_sides": {"bits": -1}}
    outcomes = {"s|33300": {
        TARGET_OBSERVABLE: {"entry_vwap": 5640.0, "exit_vwap": 5642.0,
                            "horizon_s": 10},
        TARGET_QF008: {"entry_vwap": 5640.0, "exit_vwap": 5642.0,
                       "horizon_s": 10, "candidate_side": -1}}}
    shadow = shadow_inference(models, [rec], outcomes=outcomes,
                              allow_fixture=True,
                              clock=lambda: 33310.5)
    check(shadow["models"]["obs"]["posterior_calibration"]
          ["positive_rate"] == 1.0, "obs_y1_preco_subiu")
    check(shadow["models"]["bits"]["posterior_calibration"]
          ["positive_rate"] == 0.0, "bits_y0_lado_venda_errou")
    check(shadow["models"]["bits"]["candidates_by_cut_reported_only"]
          ["0.75"] == 1, "bits_so_p_ge_cut")
    check(shadow["prediction_log"][0]["logged_before_outcome"] is False
          and shadow["orders_sent"] == 0, "log_antes_desfecho_sem_ordem")
    # p baixo QF008 nao vira entrada contraria
    rec_low = dict(rec, key="s|33310", bin=33310,
                   target_start_epoch=33321,
                   target_deadline_epoch=33332,
                   features={"obs": [1.0] + [0.0] * 20,
                             "bits": [1.0, 0, 0, -1]})
    low = shadow_inference(models, [rec_low], allow_fixture=True,
                           clock=lambda: 33320.5)
    check(low["models"]["bits"]["candidates_by_cut_reported_only"]
          ["0.60"] == 0, "bits_p_baixo_nao_contrario")
    check(low["models"]["obs"]["candidates_by_cut_reported_only"]
          ["0.60"] == 1, "obs_short_p_baixo")
    # desfecho antigo sem alvo recusado
    try:
        shadow_inference(models, [rec], allow_fixture=True,
                         clock=lambda: 33310.5,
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
    _funnel_tz_self_test(check, models)
    _runner_self_test(check, models)
    print("qf_mt5_calibration_shadow self-test: %d/%d OK"
          % (len(checks), len(checks)))
    return 0


def _funnel_tz_self_test(check, models):
    """Funil + fusos + fronteiras + dedupe (7748268822/7747057198)."""
    # 09:15 America/Sao_Paulo = 12:15 UTC = 08:15 America/Porto_Velho
    epoch_sp_0915 = datetime(2026, 12, 16, 12, 15,
                             tzinfo=timezone.utc).timestamp()
    conv = convert_epoch(epoch_sp_0915)
    check(conv["utc"].startswith("2026-12-16T12:15")
          and "T09:15" in conv["america_sao_paulo"]
          and conv["america_sao_paulo"].endswith("-03:00")
          and "T08:15" in conv["america_porto_velho"]
          and conv["america_porto_velho"].endswith("-04:00"),
          "conversao_utc_sp_ro_0915")
    # 14:00 SP = 17:00 UTC = 13:00 RO; janela [09:15,14:00) exclusiva
    win = session_window("2026-12-16", shift_seconds=0)
    check(win["start_second"] == 33300 and win["end_second"] == 50400
          and win["end_exclusive"]
          and win["end_epoch_raw"] - win["start_epoch_raw"] == 17100,
          "janela_sessao_0915_1400")
    check(session_second_of(win["start_epoch_raw"], "2026-12-16") == 33300
          and session_second_of(win["end_epoch_raw"] - 1,
                                "2026-12-16") == 50399
          and session_second_of(win["end_epoch_raw"],
                                "2026-12-16") == 50400
          and session_second_of(win["start_epoch_raw"] - 1,
                                "2026-12-16") == 33299
          and session_second_of(win["start_epoch_raw"] + 86400,
                                "2026-12-16") is None,
          "fronteiras_sessao_inclusiva_exclusiva")
    # shift declarado: mesmo segundo de sessao, epoch bruto deslocado;
    # replay e live usam a mesma semantica (sem offset duplo)
    win_shift = session_window("2026-12-16", shift_seconds=10800)
    check(win_shift["start_epoch_raw"] == win["start_epoch_raw"] - 10800
          and session_second_of(win_shift["start_epoch_raw"],
                                "2026-12-16", 10800) == 33300,
          "shift_declarado_sem_offset_duplo")
    # Galego 7810626386: prazos gravados sao UTC real (sem subtrair
    # shift); bin 12:14:10 BRT em 2026-12-17 -> alvo 12:14:21 BRT
    # = 1797520461, ack 1 s antes do alvo elegivel (delay -1, nao
    # +10799). Limite bruto de consulta continua deslocado.
    _probe = Mt5ShadowRunner.__new__(Mt5ShadowRunner)
    _probe.session_date, _probe.shift_seconds = "2026-12-17", 10800
    _k = 12 * 3600 + 14 * 60 + 10
    check(_probe._session_epoch(_k + 11) == 1797520461
          and _probe._session_epoch(_k + 10) == 1797520460
          and _probe._session_epoch(_k + 22) == 1797520472
          and (1797520460 - _probe._session_epoch(_k + 11)) == -1
          and session_window("2026-12-17", 10800)["start_epoch_raw"]
          == session_window("2026-12-17", 0)["start_epoch_raw"] - 10800,
          "prazos_utc_real_sem_subtrair_shift_10800")

    base = int(datetime(2026, 12, 16, 12, 15,
                        tzinfo=timezone.utc).timestamp())
    buy = 56 | 0x500

    def tick(sec, qty=300, msc_extra=0):
        t = base + sec
        return {"time": t, "bid": 5639.5, "ask": 5640.5, "last": 5640.0,
                "volume": qty, "time_msc": t * 1000 + msc_extra,
                "flags": buy, "volume_real": float(qty)}

    class FakeMT5:
        COPY_TICKS_ALL = 0
        ACCOUNT_TRADE_MODE_DEMO = 0
        rows = {"WDOF27": [], "DOLF27": []}

        def account_info(self):
            return type("A", (), {"login": 1, "trade_mode": 0,
                                  "server": "ClearInvestimentos-DEMO",
                                  "trade_allowed": True})()

        def terminal_info(self):
            return type("T", (), {"trade_allowed": True})()

        def copy_ticks_range(self, symbol, frm, to, flags):
            return list(self.rows[symbol])

    # funil zero: sem ticks, diagnostico para no primeiro estagio
    fake = FakeMT5()
    r0 = Mt5ShadowRunner(fake, models, mini="WDOF27", full="DOLF27",
                         session_date="2026-12-16", shift_seconds=0,
                         hypothesis="fixture", allow_fixture=True,
                         clock=lambda: base + 5)
    out0 = r0.poll(from_epoch=base, to_epoch=base + 60)
    check(out0["funnel"]["ticks"]["WDOF27"]["received"] == 0
          and out0["funnel_diagnosis"]["stopped_at"] == "ticks_recebidos"
          and out0["funnel"]["bins"]["blocked_reason"]
          == "watermark_ausente_mini", "funil_zero_diagnostico")
    r0.journal.close()

    # dedupe multiset/overlap + mesmo ms + tardio
    dup = tick(0)
    fake.rows = {"WDOF27": [dup, dict(dup)] +
                 [tick(s) for s in range(1, 60)],
                 "DOLF27": [tick(s, qty=100) for s in range(0, 60)]}
    r = Mt5ShadowRunner(fake, models, mini="WDOF27", full="DOLF27",
                        session_date="2026-12-16", shift_seconds=0,
                        hypothesis="fixture", allow_fixture=True,
                        clock=lambda: base + 5)
    out = r.poll(from_epoch=base, to_epoch=base + 60)
    ft = out["funnel"]["ticks"]["WDOF27"]
    check(ft["received"] == 61 and ft["accepted"] == 61
          and ft["duplicates_discarded"] == 0,
          "dedupe_duplicata_legitima_conta")
    out = r.poll(from_epoch=base, to_epoch=base + 60)  # overlap total
    ft = out["funnel"]["ticks"]["WDOF27"]
    check(ft["received"] == 122 and ft["accepted"] == 61
          and ft["duplicates_discarded"] == 61
          and ft["rejected"]["duplicate_overlap"] == 61,
          "dedupe_overlap_multiset")
    # excedente identico novo + tick distinto no mesmo ms do watermark
    fake.rows = {"WDOF27": [tick(59), dict(tick(59)),
                            tick(59, qty=301)],
                 "DOLF27": []}
    out = r.poll(from_epoch=base, to_epoch=base + 60)
    ft = out["funnel"]["ticks"]["WDOF27"]
    check(ft["accepted"] == 63 and ft["same_ms_new_accepted"] >= 2,
          "dedupe_excedente_e_mesmo_ms_aceitos")
    # tardio atras do watermark rejeitado com motivo
    fake.rows = {"WDOF27": [tick(10, qty=999)], "DOLF27": []}
    out = r.poll(from_epoch=base, to_epoch=base + 60)
    ft = out["funnel"]["ticks"]["WDOF27"]
    check(ft["rejected"].get("late_before_watermark") == 1
          and ft["accepted"] == 63, "tardio_rejeitado_motivo")
    # funil completo: bins/features/predict/journal-ack coerentes
    f = out["funnel"]
    entries = (f["journal"]["prediction_entries"]
               + f["journal"]["abstention_entries"])
    check(f["bins"]["emitted_cumulative"] > 0
          and f["bins"]["snapshot_mini"] > 0
          and sum(v["built"] + v["missing"]
                  for v in f["features"].values())
          == f["bins"]["emitted_cumulative"] * len(models)
          and sum(v["calls"] for v in f["predict"].values()) > 0
          and entries > 0 and f["journal"]["acks"] == entries
          and out["funnel_diagnosis"]["stopped_at"] is None,
          "funil_completo_coerente")
    rep = r.report()
    check(rep["funnel"]["acks"] == entries
          and rep["funnel"]["last_heartbeat_funnel"]["journal"]["acks"] == entries
          and rep["runner"]["funnel_diagnosis"]["stopped_at"] is None
          and rep["runner"]["funnel"]["session_window"]["start_second"]
          == 33300, "funil_no_report_journal")
    r.journal.close()


def _runner_self_test(check, models):
    """Runner MT5 falso v3: journal, reinicio, parcial, erros."""
    import tempfile
    base = int(datetime(2026, 12, 16, 12, 15,
                        tzinfo=timezone.utc).timestamp())
    now = [base + 5]  # relogio real injetado: antes dos alvos

    def tick(sec, last, qty, flags, day=0):
        t = base + day * 86400 + sec
        return {"time": t, "bid": last - 0.5, "ask": last + 0.5,
                "last": last, "volume": qty, "time_msc": t * 1000,
                "flags": flags, "volume_real": float(qty)}
    buy = 56 | 0x500
    mini_ticks = [tick(s, 5640.0, 300, buy) for s in range(0, 200)]
    full_ticks = [tick(s, 5640.0, 100, buy) for s in range(0, 200)]
    wrong = [tick(s, 5640.0, 300, buy, day=1) for s in range(0, 50)]

    class FakeMT5:
        COPY_TICKS_ALL = 0
        ACCOUNT_TRADE_MODE_DEMO = 0
        demo = True
        fail_once = False
        reconnect_real = False
        copy_calls = 0

        def account_info(self):
            return type("A", (), {
                "login": 123456 if self.demo else 999999,
                "trade_mode": 0 if self.demo else 2,
                "server": "ClearInvestimentos-DEMO" if self.demo
                else "ClearInvestimentos-REAL",
                "trade_allowed": True, "trade_expert": True})()

        def terminal_info(self):
            return type("T", (), {"trade_allowed": True,
                                  "tradeapi_disabled": False})()

        def last_error(self):
            return (-1, "fixture_erro")

        def initialize(self):
            if self.reconnect_real:
                self.demo = False
            return True

        def copy_ticks_range(self, symbol, frm, to, flags):
            self.copy_calls += 1
            if self.fail_once:
                self.fail_once = False
                return None
            src = mini_ticks if symbol == "WDOF27" else full_ticks
            rows = [t for t in src if frm <= t["time"] < to]
            if symbol == "WDOF27":
                rows += [t for t in wrong if frm <= t["time"] < to]
            return rows

    with tempfile.TemporaryDirectory() as td:
        jpath = os.path.join(td, "journal.jsonl")
        fake = FakeMT5()
        runner = Mt5ShadowRunner(
            fake, models, mini="WDOF27", full="DOLF27",
            session_date="2026-12-16", shift_seconds=0,
            hypothesis="rotulo_bruto_fixture", allow_fixture=True,
            journal_path=jpath, clock=lambda: now[0])
        # bin parcial: watermark 9:15:35, bin 33300 saida k+21=33321
        # fecha so com watermark >=33322 -> pendente, nao congela
        out1 = runner.poll(from_epoch=base, to_epoch=base + 21)
        check(out1["prediction_log_entries"] > 0, "runner_log_previsao")
        check(all(e["predicted_at_epoch"] == base + 5 and
                  e["eligible"] for e in runner.prediction_log),
              "runner_timestamp_real_elegivel")
        check(runner.pending_outcomes and
              all("parcial" in r for v in
                  runner.pending_outcomes.values() for r in v.values()),
              "runner_bin_saida_parcial_pendente")
        check(not runner.outcomes, "runner_sem_desfecho_parcial")
        n_log = len(runner.prediction_log)
        runner.poll(from_epoch=base, to_epoch=base + 21)
        check(len(runner.prediction_log) == n_log, "runner_dedupe_bin")
        # sessao incorreta contada e fora
        runner.poll(from_epoch=base + 86400, to_epoch=base + 86450)
        check(runner.counters["wrong_session_ticks"] > 0,
              "runner_sessao_incorreta_contada")
        # MT5 None != vazio: erro + reconexao + retry
        fake.fail_once = True
        runner.poll(from_epoch=base + 21, to_epoch=base + 120)
        check(runner.counters["mt5_none_errors"] == 1 and
              runner.counters["mt5_reconnected"] == 1,
              "runner_none_reconexao")
        check(len(runner.outcomes) > 0, "runner_desfecho_apos_k22")
        hs = {h for v in runner.outcomes_by_horizon.values()
              for t in v.values() for h in t}
        check(10 in hs and 30 in hs and 60 in hs
              and all(oc["exit_second"] == oc["bin"] + 11 + h
                      for v in runner.outcomes_by_horizon.values()
                      for t in v.values() for h, oc in t.items()),
              "maturacao_real_por_horizonte_sem_replicar_label")
        rep = runner.report()
        check(rep["source"] == "journal_sem_repredicao" and
              rep["orders_sent"] == 0, "runner_report_journal")
        runner.journal.close()
        # reinicio: recupera journal, nao re-prediz; linha parcial
        with open(jpath, "a") as fh:
            fh.write('{"type":"prediction","seq":999')
        runner2 = Mt5ShadowRunner(
            FakeMT5(), models, mini="WDOF27", full="DOLF27",
            session_date="2026-12-16", shift_seconds=0,
            hypothesis="rotulo_bruto_fixture", allow_fixture=True,
            journal_path=jpath, clock=lambda: now[0])
        check(runner2.counters["journal_recovered_partial_lines"] == 1,
              "journal_linha_parcial_recuperada")
        n2 = len(runner2.prediction_log)
        runner2.poll(from_epoch=base, to_epoch=base + 120)
        check(len(runner2.prediction_log) == n2,
              "reinicio_sem_repredizer")
        # troca DEMO->REAL em poll posterior: leitura permitida,
        # mudanca registrada/segmentada sem credenciais (v5)
        runner2.mt5.demo = False
        out_real = runner2.poll(from_epoch=base, to_epoch=base + 10)
        check(out_real["account_mode"] == "real" and
              out_real["connection_segment"] == 2 and
              runner2.counters["connection_changes"] == 1,
              "troca_demo_real_leitura_permitida_segmentada")
        prov = [e for e in runner2.journal.entries
                if e["type"] == "connection_provenance"]
        check(len(prov) == 1 and
              prov[0]["previous"]["account_mode"] == "demo" and
              prov[0]["current"]["account_mode"] == "real" and
              prov[0]["current"]["credentials_recorded"] is False and
              prov[0]["current"]["account_number_recorded"] is False
              and "999999" not in json.dumps(prov),
              "proveniencia_sem_credenciais")
        rep2 = runner2.report()
        check(rep2["account_modes_observed"] == ["demo", "real"] and
              len(rep2["connection_segments"]) == 2,
              "report_segmentos_conexao")
        runner2.journal.close()
    # lote atrasado contendo o futuro: inelegivel, fora das metricas
    late_rec = {"key": "s|33300", "session": "s", "bin": 33300,
                "event_timestamp_epoch": base + 10,
                "target_start_epoch": base + 11,
                "target_deadline_epoch": base + 22,
                "features": {"obs": [0.0] * 21,
                             "bits": [0.0, 0, 0, -1]},
                "candidate_sides": {"bits": -1}}
    late = shadow_inference(
        models, [late_rec], allow_fixture=True,
        clock=lambda: base + 500,
        outcomes={"s|33300": {
            TARGET_OBSERVABLE: {"entry_vwap": 5640.0,
                                "exit_vwap": 5642.0, "horizon_s": 10},
            TARGET_QF008: {"entry_vwap": 5640.0, "exit_vwap": 5642.0,
                           "horizon_s": 10, "candidate_side": -1}}})
    check(late["models"]["obs"]["late_ineligible"] == 1 and
          late["models"]["obs"]["inferences"] == 0 and
          "posterior_calibration" not in late["models"]["obs"],
          "lote_futuro_atrasado_inelegivel")
    check(late["prediction_log"][0]["delay_vs_target_start_s"] == 489
          and late["prediction_log"][0]["logged_before_outcome"]
          is False, "atraso_e_log_retrospectivo")

    # --- v4 (Chat 7742810843 / Galego 7742828051) ---
    no_asset = _fixture_model(); del no_asset["asset"]
    no_asset["manifest_sha256"] = _canonical_sha256(
        {k: v for k, v in no_asset.items() if k != "manifest_sha256"})
    try:
        load_pinned_model(no_asset, no_asset["manifest_sha256"],
                          allow_fixture=True)
        check(False, "asset_ausente_sem_default")
    except ValueError:
        check(True, "asset_ausente_sem_default")
    # eligible=None (sem ack) nunca prospectivo
    rep_none = journal_report([
        {"type": "header", "session_date": "2026-12-16",
         "mini": "WDOF27", "full": "DOLF27", "asset": "WDO",
         "prospective": True, "model_pins": {}},
        {"type": "prediction", "seq": 1, "model": "obs",
         "key": "2026-12-16|33300", "target": TARGET_OBSERVABLE,
         "asset": "WDO", "probability": 0.9, "eligible": None,
         "candidate_side": None}])
    check(rep_none["prospective"] is False and
          rep_none["models"]["obs"]["eligibility_unknown"] == 1 and
          rep_none["models"]["obs"]["inferences_eligible"] == 0,
          "eligible_none_nao_prospectivo")
    with tempfile.TemporaryDirectory() as td:
        # timestamp apos persistencia: inferencia antes do alvo,
        # fsync depois -> atrasado/inelegivel, ack no journal
        times = iter([33310.8, 33311.2, 33310.8, 33311.2])
        journal = ShadowJournal(os.path.join(td, "j.jsonl"))
        journal.ensure_header({
            "session_date": "2026-12-16", "mini": "WDOF27",
            "full": "DOLF27", "asset": "WDO", "hypothesis": "fx",
            "shift_seconds": 0, "prospective": True,
            "model_pins": {n: pin for n, (_m, pin) in models.items()}})
        timed = shadow_inference(
            models, [dict(late_rec, target_start_epoch=33311,
                          target_deadline_epoch=33322)],
            allow_fixture=True, prospective=True,
            clock=lambda: next(times), journal=journal)
        check(timed["models"]["obs"]["late_ineligible"] == 1 and
              timed["prediction_log"][0]["persisted_at_epoch"] == 33311.2
              and timed["prediction_log"][0][
                  "inference_completed_at_epoch"] == 33310.8,
              "timestamp_apos_persistencia")
        check(any(e["type"] == "prediction_persisted" and
                  e["eligible"] is False for e in journal.entries),
              "ack_persistencia_no_journal")
        journal.close()
        # bin liberado no fechamento k+10 (watermark sec10), margem 1s;
        # tick do alvo (sec11, preco extremo) nao muda a previsao
        probs = []
        for label, to_epoch in (("sem_alvo", base + 11),
                                ("com_alvo", base + 12)):
            if label == "com_alvo":
                mini_ticks[11] = tick(11, 9999.0, 300, buy)
            r = Mt5ShadowRunner(
                FakeMT5(), models, mini="WDOF27", full="DOLF27",
                session_date="2026-12-16", shift_seconds=0,
                hypothesis="rotulo_bruto_fixture", allow_fixture=True,
                prospective=True, poll_interval_s=0.2,
                journal_path=os.path.join(td, label + ".jsonl"),
                clock=lambda: base + 10.5)
            r.poll(from_epoch=base, to_epoch=to_epoch)
            rows = [e for e in r.prediction_log
                    if e["bin"] == 33300 and e["model"] == "obs"]
            check(len(rows) == 1 and rows[0]["eligible"] is True,
                  "bin_liberado_k10_" + label)
            probs.append(rows[0]["probability"])
            check(r.journal.entries[0]["type"] == "header" and
                  r.journal.entries[0]["model_pins"] ==
                  {n: pin for n, (_m, pin) in models.items()},
                  "journal_header_pins_" + label)
            r.journal.close()
            if label == "com_alvo":
                mini_ticks[11] = tick(11, 5640.0, 300, buy)
        check(probs[0] == probs[1], "tick_alvo_nao_entra_features")
        # cabecalho divergente recusado no reinicio
        try:
            Mt5ShadowRunner(
                FakeMT5(), models, mini="WDOF27", full="DOLF27",
                session_date="2026-12-17", shift_seconds=0,
                hypothesis="rotulo_bruto_fixture", allow_fixture=True,
                journal_path=os.path.join(td, "sem_alvo.jsonl"),
                clock=lambda: base + 10.5)
            check(False, "journal_header_divergente_recusado")
        except ValueError:
            check(True, "journal_header_divergente_recusado")
        # Chat 7742900625: None -> initialize reconecta REAL ->
        # leitura segue, proveniencia registrada, sem ordens
        fake_real = FakeMT5()
        fake_real.fail_once = True
        fake_real.reconnect_real = True
        r_real = Mt5ShadowRunner(
            fake_real, models, mini="WDOF27", full="DOLF27",
            session_date="2026-12-16", shift_seconds=0,
            hypothesis="rotulo_bruto_fixture", allow_fixture=True,
            journal_path=os.path.join(td, "real.jsonl"),
            clock=lambda: base + 10.5)
        out_rec = r_real.poll(from_epoch=base, to_epoch=base + 60)
        check(out_rec["account_mode"] == "real" and
              fake_real.copy_calls > 1 and
              r_real.counters["mt5_reconnected"] == 1 and
              r_real.counters["connection_change_to_real"] == 1,
              "reconexao_real_leitura_segue_proveniencia")
        check(not hasattr(r_real, "order_send") and
              out_rec["orders_sent"] == 0,
              "sem_superficie_ordem_real")
        r_real.journal.close()
        # conta REAL desde o inicio tambem coleta; modo desconhecido
        # (contest/sem servidor) fail-closed
        fake_start_real = FakeMT5(); fake_start_real.demo = False
        r_sr = Mt5ShadowRunner(
            fake_start_real, models, mini="WDOF27", full="DOLF27",
            session_date="2026-12-16", shift_seconds=0,
            hypothesis="rotulo_bruto_fixture", allow_fixture=True,
            journal_path=os.path.join(td, "start_real.jsonl"),
            clock=lambda: base + 10.5)
        check(r_sr.poll(from_epoch=base, to_epoch=base + 30)[
            "account_mode"] == "real", "real_desde_inicio_coleta")
        r_sr.journal.close()

        class UnknownMT5(FakeMT5):
            def account_info(self):
                return type("A", (), {"login": 1, "trade_mode": 1,
                                      "server": None})()
        try:
            Mt5ShadowRunner(
                UnknownMT5(), models, mini="WDOF27", full="DOLF27",
                session_date="2026-12-16", shift_seconds=0,
                hypothesis="rotulo_bruto_fixture", allow_fixture=True,
                journal_path=os.path.join(td, "unknown.jsonl"),
                clock=lambda: base + 10.5)
            check(False, "proveniencia_desconhecida_fail_closed")
        except ValueError:
            check(True, "proveniencia_desconhecida_fail_closed")
        # nenhuma chamada de ordem no codigo do runner
        src = open(__file__).read()
        check(("order_" + "send(") not in src and
              ("order_" + "check(") not in src,
              "codigo_sem_chamada_ordem")


def _load_models_manifest(path):
    """Manifesto de modelos: {models:{nome:{manifest|manifest_path,pin}}}."""
    with open(path) as fh:
        payload = json.load(fh)
    models = {}
    for name, v in payload["models"].items():
        manifest = v.get("manifest")
        if manifest is None:
            with open(v["manifest_path"]) as fh:
                manifest = json.load(fh)
        models[name] = (manifest, v["pin"])
    return models


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--shadow-json",
                    help="JSON {models:{nome:{manifest,pin}},records,"
                         "outcomes por alvo}")
    ap.add_argument("--allow-fixture", action="store_true",
                    help="somente teste explicito; padrao recusa fixture")
    ap.add_argument("--output")
    ap.add_argument("--report-journal",
                    help="report a partir do journal, sem re-predizer")
    ap.add_argument("--run-mt5", action="store_true",
                    help="polling read-only MT5 (REAL ou DEMO, sem ordens) com journal")
    ap.add_argument("--models-manifest",
                    help="JSON {models:{nome:{manifest_path,pin}}}")
    ap.add_argument("--mini"); ap.add_argument("--full")
    ap.add_argument("--session-date")
    ap.add_argument("--shift-seconds", type=int, default=0)
    ap.add_argument("--hypothesis")
    ap.add_argument("--journal")
    ap.add_argument("--polls", type=int, default=1)
    ap.add_argument("--poll-interval-s", type=float,
                    default=DEFAULT_POLL_INTERVAL_S)
    ap.add_argument("--window-s", type=int, default=900)
    ap.add_argument("--prospective", action="store_true")
    args = ap.parse_args(argv)
    if args.self_test:
        return self_test()
    if args.report_journal:
        journal = ShadowJournal(args.report_journal)
        out = journal_report(journal.entries)
        journal.close()
    elif args.run_mt5:
        if not (args.models_manifest and args.mini and args.full and
                args.session_date and args.hypothesis and args.journal):
            ap.error("--run-mt5 exige --models-manifest --mini --full "
                     "--session-date --hypothesis --journal")
        import MetaTrader5 as mt5
        if not mt5.initialize():
            raise SystemExit("mt5_initialize_falhou:%s"
                             % (mt5.last_error(),))
        if args.prospective and not 0 < args.poll_interval_s < 1.0:
            ap.error("polling prospectivo deve caber na margem de 1s")
        runner = Mt5ShadowRunner(
            mt5, _load_models_manifest(args.models_manifest),
            mini=args.mini, full=args.full,
            session_date=args.session_date,
            shift_seconds=args.shift_seconds,
            hypothesis=args.hypothesis,
            allow_fixture=args.allow_fixture,
            prospective=args.prospective, journal_path=args.journal,
            poll_interval_s=args.poll_interval_s)
        next_poll = time.monotonic()
        for i in range(args.polls):
            now_raw = int(time.time()) - args.shift_seconds
            print(json.dumps(runner.poll(
                from_epoch=now_raw - args.window_s,
                to_epoch=now_raw + 60), ensure_ascii=False))
            next_poll += args.poll_interval_s
            if i + 1 < args.polls:
                time.sleep(max(0.0, next_poll - time.monotonic()))
        out = runner.report()
        runner.journal.close()
    elif args.shadow_json:
        with open(args.shadow_json) as fh:
            payload = json.load(fh)
        models = {n: (v["manifest"], v["pin"])
                  for n, v in payload["models"].items()}
        out = shadow_inference(models, payload["records"],
                               outcomes=payload.get("outcomes"),
                               allow_fixture=args.allow_fixture)
    else:
        ap.error("use --self-test, --shadow-json, --report-journal "
                 "ou --run-mt5")
    text = json.dumps(out, indent=2, ensure_ascii=False)
    if args.output:
        with open(args.output, "w") as fh:
            fh.write(text)
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
