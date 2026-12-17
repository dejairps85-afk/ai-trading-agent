#!/usr/bin/env python3
"""Ensaio SEPARADO de features observaveis MT5, SEM agressor (Chat 7741226100).

Trilha experimental explicita, distinta da trilha de bits BUY/SELL do
provedor (qf_mt5_training_pipeline, hipotese nao validada) e dos modelos
Profit congelados. Nenhuma feature usa bits BUY/SELL nem chama direcao
estimada de agressor real: negocios ambiguos BUY+SELL e sem lado ENTRAM
(sao negocios observaveis), cotacoes so alimentam spread quando valido
(0<bid<ask). Flags brutas/unknown preservadas e contadas, nunca removidas;
linhas estruturalmente invalidas/cruzadas excluidas e contadas.

Features por bin 10s k (decisao k+11, como QF008), so com dados <= fim do
bin k e historico k-10/k-20/k-30: retornos VWAP mini (bin, 30s, 60s),
volume, frequencia, tamanho medio, fracao de volume em lotes grandes
(qtd>=250 mini / >=100 cheio, sem lado), range, pressao de preco
(last-VWAP e posicao do last no range), volatilidade realizada dos
retornos de bin, spread medio valido, relacao cheio/mini (volume,
retorno, diferenca de retorno). Alvo causal de preco: VWAP mini do
segundo k+11 -> k+21 sobe (1) ou nao (0); entrada/saida VWAP p/ markout.

Piloto pre-registrado p/ 7 sessoes auditadas: 5 treino + 1 embargo + 1
teste (walk_forward_splits min_train=5, embargo=1; primeiro split).
Piloto NAO e evidencia robusta; sem selecao de corte no teste
(cut_selected=None, cortes 0.60-0.75 reportados), ampliar historico e
reservar holdout posterior. RF original (100/depth4/leaf30/seed42) +
baseline constante. Markout liquido sem sobrepor posicoes, custos
WIN R$1 / WDO R$2.40 ida/volta, slippage total 0/1/2 ticks; markout
nao e fill/backtest executavel. Fit SO com authorize_fit=True explicito;
padrao bloqueia sem importar sklearn. Sem promocao, sem ordens.
"""
import argparse, hashlib, json, math, os
from collections import Counter, defaultdict
from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo

from profit_rf_confidence import CUTS
from profit_rf_pilot import START, END
from qf_mt5_data_profile import LARGE_LOT, _ROLE_PREFIX, _SYMBOL_RE
from qf_mt5_flags_diagnostic import diagnose_events
from qf_mt5_training_pipeline import (ECONOMICS, RF_PARAMS, _canonical_sha256,
                                      SLIPPAGE_SENSITIVITY_TICKS,
                                      validate_data_manifest,
                                      walk_forward_splits, _metrics)

ENSAIO_VERSION = "qf-mt5-observable-features-v3"
SESSION_TZ = ZoneInfo("America/Sao_Paulo")
EXPORT_SCHEMA = "qf-mt5-observable-rf-v1"  # proprio; NAO schema QF008
PILOT_TRAIN_DATES = ("2026-12-04", "2026-12-07", "2026-12-08",
                     "2026-12-09", "2026-12-10")
PILOT_EMBARGO_DATE = "2026-12-11"
PILOT_TEST_DATE = "2026-12-14"
PILOT_ARTIFACT_CUTOFF = "2026-12-10"
FEATURE_NAMES = (
    "mini_ret_bin", "mini_ret_30s", "mini_ret_60s",
    "mini_log_volume", "mini_log_count", "mini_mean_trade_size",
    "mini_large_volume_share", "mini_range_ticks",
    "mini_last_minus_vwap_ticks", "mini_last_range_position",
    "mini_realized_vol_60s", "mini_spread_ticks_mean",
    "mini_volume_ratio_vs_30s", "mini_count_ratio_vs_30s",
    "full_ret_bin", "full_log_volume", "full_log_count",
    "full_large_volume_share", "full_spread_ticks_mean",
    "full_mini_volume_ratio", "full_minus_mini_ret_bin",
)
TICK = {"WDO": 0.5, "WIN": 5.0}


def build_observable_bins(rows, *, symbol, role, shift_seconds, hypothesis,
                          session_date):
    """Ticks copy_ticks_* -> bins observaveis 10s + precos/segundo.

    Sem agressor: bits BUY/SELL ignorados p/ features (conflitos so
    contados em qualidade). Negocio = LAST|VOLUME estruturalmente aceito,
    last>0, quantidade inteira volume==volume_real>0. Spread so de
    linhas com 0<bid<ask (cruzado/zerado nao entra, sem preco ficticio).
    session_date explicita; outra data excluida/contada.
    """
    if role not in LARGE_LOT:
        raise ValueError("role mini|full")
    m = _SYMBOL_RE.fullmatch(symbol) if isinstance(symbol, str) else None
    if not m or m.group(1) not in _ROLE_PREFIX[role]:
        raise ValueError("simbolo/contrato incompativel com role")
    if type(shift_seconds) is not int or not str(hypothesis).strip():
        raise ValueError("shift inteiro e hipotese rotulada obrigatorios")
    try:
        sess = date.fromisoformat(session_date)
    except (TypeError, ValueError):
        raise ValueError("session_date ISO obrigatoria")
    if sess.isoformat() != session_date:
        raise ValueError("session_date ISO obrigatoria")
    diag = diagnose_events(rows, symbol=symbol)
    bins, prices = {}, defaultdict(lambda: [0.0, 0.0])
    quality, unknown_hist = Counter(), Counter()
    for t in diag["records"]:
        quality["rows"] += 1
        if t["flags_unknown"]:
            quality["rows_unknown_flags"] += 1
            unknown_hist[t["flags_unknown"]] += 1
        if t["aggressor"] is None and t["event_type"] in ("trade", "trade_quote"):
            quality["ambiguous_or_noside_trades_included"] += 1
        if not t["structural_accepted"]:
            quality["structural_rejected"] += 1
            continue
        if (type(t["time"]) is not int or type(t["time_msc"]) is not int
                or t["time"] <= 0 or abs(t["time_msc"] // 1000 - t["time"]) > 1):
            quality["invalid_time_or_time_msc"] += 1
            continue
        dt = datetime.fromtimestamp(t["time"] + shift_seconds,
                                    tz=timezone.utc).astimezone(SESSION_TZ)
        if dt.date() != sess:
            quality["other_session_date"] += 1
            continue
        sec = dt.hour * 3600 + dt.minute * 60 + dt.second
        if not START <= sec < END:
            quality["outside_window"] += 1
            continue
        k = sec - sec % 10
        b = bins.setdefault(k, {"pv": 0.0, "volume": 0, "count": 0,
                                "large_volume": 0, "high": None, "low": None,
                                "last": None, "spread_sum": 0.0,
                                "spread_n": 0})
        bid, ask = t["bid"], t["ask"]
        if bid and ask and 0 < bid < ask:
            b["spread_sum"] += ask - bid
            b["spread_n"] += 1
        else:
            quality["spread_invalid_or_absent"] += 1
        if t["event_type"] not in ("trade", "trade_quote"):
            quality["quotes"] += 1
            continue
        qty = t["volume_real"]
        if (not t["last"] or t["last"] <= 0 or qty is None or qty <= 0
                or qty != int(qty) or t["volume"] != int(qty)):
            quality["invalid_trade_price_or_qty"] += 1
            continue
        qty = int(qty)
        b["pv"] += t["last"] * qty
        b["volume"] += qty
        b["count"] += 1
        if qty >= LARGE_LOT[role]:
            b["large_volume"] += qty
        b["high"] = t["last"] if b["high"] is None else max(b["high"], t["last"])
        b["low"] = t["last"] if b["low"] is None else min(b["low"], t["last"])
        b["last"] = t["last"]
        pr = prices[sec]
        pr[0] += t["last"] * qty
        pr[1] += qty
        quality["trades_in_bins"] += 1
    for b in bins.values():
        b["vwap"] = b["pv"] / b["volume"] if b["volume"] else None
        b["spread_mean"] = (b["spread_sum"] / b["spread_n"]
                            if b["spread_n"] else None)
    return {"symbol": symbol, "role": role, "hypothesis": hypothesis,
            "shift_seconds": shift_seconds, "session_date": session_date,
            "bins": {int(k): bins[k] for k in sorted(bins)},
            "prices": {int(k): v for k, v in sorted(prices.items())},
            "quality": dict(quality),
            "unknown_flags_histogram": {str(k): v for k, v in
                                        sorted(unknown_hist.items())}}


def _ret(bins, k, back):
    a, b = bins.get(k), bins.get(k - back)
    if not a or not b or not a["vwap"] or not b["vwap"]:
        return 0.0
    return math.log(a["vwap"] / b["vwap"])


def _features(mini, full, k, tick):
    """Vetor observavel causal do bin k; None se mini sem negocio."""
    b = mini.get(k)
    if not b or not b["volume"]:
        return None
    f = full.get(k) or {"volume": 0, "count": 0, "large_volume": 0,
                        "vwap": None, "spread_mean": None}
    hist_vol = sum(mini[k - d]["volume"] for d in (10, 20, 30)
                   if k - d in mini)
    hist_cnt = sum(mini[k - d]["count"] for d in (10, 20, 30)
                   if k - d in mini)
    rets = [_ret(mini, k - d, 10) for d in (0, 10, 20, 30, 40, 50)
            if k - d in mini and k - d - 10 in mini]
    rvol = (math.sqrt(sum(r * r for r in rets)) if rets else 0.0)
    rng = (b["high"] - b["low"]) if b["high"] is not None else 0.0
    return [
        _ret(mini, k, 10), _ret(mini, k, 30), _ret(mini, k, 60),
        math.log1p(b["volume"]), math.log1p(b["count"]),
        b["volume"] / b["count"],
        b["large_volume"] / b["volume"],
        rng / tick,
        (b["last"] - b["vwap"]) / tick,
        (b["last"] - b["low"]) / rng if rng > 0 else 0.5,
        rvol,
        (b["spread_mean"] / tick) if b["spread_mean"] is not None else 0.0,
        b["volume"] / hist_vol if hist_vol else 0.0,
        b["count"] / hist_cnt if hist_cnt else 0.0,
        _ret(full, k, 10), math.log1p(f["volume"]), math.log1p(f["count"]),
        (f["large_volume"] / f["volume"]) if f["volume"] else 0.0,
        (f["spread_mean"] / tick) if f["spread_mean"] is not None else 0.0,
        (f["volume"] / b["volume"]) if b["volume"] else 0.0,
        _ret(full, k, 10) - _ret(mini, k, 10),
    ]


def observable_examples(session, *, asset):
    """Sessao {date, mini, full} (build_observable_bins) -> X, y, meta.

    Todo bin k com negocio mini e precos k+11/k+21; decisao k+11,
    alvo VWAP k+11->k+21 sobe. Sem candidato por imbalance (isso
    exigiria agressor): universo e todos os bins negociados.
    """
    if asset not in TICK:
        raise ValueError("asset WIN|WDO")
    mini, full = session["mini"]["bins"], session["full"]["bins"]
    prices = session["mini"]["prices"]
    X, y, meta = [], [], []
    for k in sorted(mini):
        if k + 21 >= END or k + 11 not in prices or k + 21 not in prices:
            continue
        x = _features(mini, full, k, TICK[asset])
        if x is None or len(x) != len(FEATURE_NAMES):
            continue
        entry = prices[k + 11][0] / prices[k + 11][1]
        exit_ = prices[k + 21][0] / prices[k + 21][1]
        X.append(x)
        y.append(int(exit_ > entry))
        meta.append({"date": session["date"], "k": int(k),
                     "entry_vwap": entry, "exit_vwap": exit_})
    return X, y, meta


def net_markout_directional(meta, probs, *, asset, cut,
                            slippage_ticks_total=1):
    """Long se p>=cut, short se p<=1-cut, senao abstem; sem sobrepor.

    Direcao e saida do modelo observavel, NAO agressor. Markout VWAP
    10s menos custo/slippage; nao fill/backtest executavel.
    """
    if asset not in ECONOMICS:
        raise ValueError("asset WIN|WDO")
    if slippage_ticks_total not in SLIPPAGE_SENSITIVITY_TICKS:
        raise ValueError("slippage_ticks_total em (0,1,2)")
    e = ECONOMICS[asset]
    order = sorted(range(len(meta)),
                   key=lambda i: (meta[i]["date"], meta[i]["k"]))
    curve = peak = max_dd = 0.0
    nets, skipped, busy = [], 0, {}
    for i in order:
        m, p = meta[i], probs[i]
        side = 1 if p >= cut else (-1 if p <= 1 - cut else 0)
        if not side:
            continue
        if m["k"] + 11 < busy.get(m["date"], -1):
            skipped += 1
            continue
        busy[m["date"]] = m["k"] + 21
        net = (side * (m["exit_vwap"] - m["entry_vwap"]) * e["point_brl"]
               - e["fee_brl"] - slippage_ticks_total * e["tick_brl"])
        nets.append(net)
        curve += net
        peak = max(peak, curve)
        max_dd = max(max_dd, peak - curve)
    return {"cut": cut, "accepted_non_overlapping": len(nets),
            "skipped_overlap": skipped, "net_brl": curve,
            "mean_net_brl": curve / len(nets) if nets else None,
            "max_drawdown_brl": max_dd,
            "fee_brl_round_trip": e["fee_brl"],
            "slippage_ticks_total": slippage_ticks_total,
            "note": "markout direcional sem sobrepor; nao fill/backtest"}


def pilot_split(dates):
    """Piloto 5 treino + 1 embargo + 1 teste (primeiro split expansivo)."""
    splits = walk_forward_splits(dates, min_train_sessions=5,
                                 embargo_sessions=1)
    if not splits:
        raise ValueError("piloto exige >=7 sessoes auditadas")
    return splits[0]



def export_observable_candidate(model, *, asset, training_dates,
                                embargo_dates, test_date, cutoff_date,
                                data_manifest_sha256, hypothesis,
                                profile_version="qf-mt5-data-profile-v3",
                                sklearn_version="fixture-sem-sklearn",
                                config_profile="research"):
    """Exporta candidato observavel JA treinado (nunca treina aqui).

    Schema PROPRIO qf-mt5-observable-rf-v1 (21 nomes/ordem), sem
    reutilizar schema QF008 incompativel. Corte do artefato explicito;
    embargo/teste fora do ajuste; cut_selected=None, sem promocao.
    """
    if [int(c) for c in model.classes_] != [0, 1]:
        raise ValueError("classes_divergentes_de_0_1")
    if int(model.n_features_in_) != len(FEATURE_NAMES):
        raise ValueError("n_features_divergente_de_21")
    if max(training_dates) > cutoff_date:
        raise ValueError("treino_posterior_ao_corte")
    if test_date in training_dates or set(embargo_dates) & set(training_dates):
        raise ValueError("embargo_teste_no_treino")
    params = dict(model.get_params())
    if config_profile == "research":
        for key, expected in RF_PARAMS.items():
            if params.get(key) != expected:
                raise ValueError("hiperparametro_divergente:" + key)
        if len(model.estimators_) != RF_PARAMS["n_estimators"]:
            raise ValueError("n_arvores_divergente")
    trees = []
    for est in model.estimators_:
        tree, nodes = est.tree_, []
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
        "ensaio_version": ENSAIO_VERSION, "asset": asset,
        "feature_names": list(FEATURE_NAMES), "classes": [0, 1],
        "hyperparameters": params, "training_dates": list(training_dates),
        "embargo_dates": list(embargo_dates), "test_date": test_date,
        "artifact_cutoff_date": cutoff_date,
        "data_manifest_sha256": data_manifest_sha256,
        "profile_version": profile_version, "hypothesis": hypothesis,
        "sklearn_version": sklearn_version, "cut_selected": None,
        "probability_calibrated": False, "promotion_approved": False,
        "order_permission": False, "trees": trees}
    manifest["manifest_sha256"] = _canonical_sha256(manifest)
    return manifest


def load_observable_candidate(manifest, expected_sha256,
                              allow_fixture=False):
    """Valida candidato exportado com pin EXTERNO; fail-closed."""
    if not isinstance(manifest, dict) or manifest.get("schema") != EXPORT_SCHEMA:
        raise ValueError("schema_invalido")
    if manifest.get("config_profile") == "fixture" and not allow_fixture:
        raise ValueError("fixture_nao_autorizada")
    if tuple(manifest.get("feature_names") or ()) != FEATURE_NAMES:
        raise ValueError("feature_names_divergentes")
    body = {k: v for k, v in manifest.items() if k != "manifest_sha256"}
    if _canonical_sha256(body) != manifest.get("manifest_sha256"):
        raise ValueError("manifest_sha256_autocontido_divergente")
    if expected_sha256 != manifest["manifest_sha256"]:
        raise ValueError("pin_externo_divergente")
    return manifest


def predict_proba_export(manifest, vector):
    """predict_proba do export (float32 na comparacao, como sklearn)."""
    if len(vector) != len(FEATURE_NAMES):
        raise ValueError("vetor_nao_tem_21_features")
    import struct
    x = [struct.unpack("f", struct.pack("f", float(v)))[0] for v in vector]
    total = [0.0, 0.0]
    for tree in manifest["trees"]:
        node = tree["nodes"][0]
        while "leaf_counts" not in node:
            node = tree["nodes"][node["left"] if x[node["feature"]]
                                 <= node["threshold"] else node["right"]]
        c = node["leaf_counts"]
        ssum = c[0] + c[1]
        total[0] += c[0] / ssum
        total[1] += c[1] / ssum
    n = len(manifest["trees"])
    return [total[0] / n, total[1] / n]


def parity_observable(manifest, vectors, expected_probas, tolerance=1e-12):
    """Paridade export vs estimador; expected obrigatorio."""
    if not vectors or len(vectors) != len(expected_probas):
        raise ValueError("expected_ausente_ou_desalinhado")
    diffs = []
    for idx, (vector, expected) in enumerate(zip(vectors, expected_probas)):
        got = predict_proba_export(manifest, vector)
        for cls in (0, 1):
            if abs(got[cls] - float(expected[cls])) > tolerance:
                diffs.append({"index": idx, "class": cls, "got": got[cls],
                              "expected": float(expected[cls])})
    return {"match": not diffs, "compared": len(vectors),
            "tolerance": tolerance, "diffs": diffs}


def run_ensaio(sessions, *, asset, authorize_fit=False,
               estimator_factory=None, data_manifest_sha256=None,
               hypothesis="features_observaveis_sem_agressor",
               config_profile="research"):
    """Piloto 5+embargo+1; bloqueado sem authorize_fit explicito."""
    by_date = {}
    for s in sessions:
        if s["date"] in by_date:
            raise ValueError("sessao duplicada")
        by_date[s["date"]] = observable_examples(s, asset=asset)
    split = pilot_split(sorted(by_date))
    if tuple(split["train_dates"]) != PILOT_TRAIN_DATES or \
            split["embargo_dates"] != [PILOT_EMBARGO_DATE] or \
            split["test_date"] != PILOT_TEST_DATE:
        raise ValueError("piloto_exige_treino_04-10_embargo_11_teste_14")
    Xtr = [x for d in split["train_dates"] for x in by_date[d][0]]
    ytr = [v for d in split["train_dates"] for v in by_date[d][1]]
    Xte, yte, meta = by_date[split["test_date"]]
    out = {"version": ENSAIO_VERSION, "asset": asset, "split": split,
           "feature_names": list(FEATURE_NAMES),
           "train_examples": len(Xtr), "test_examples": len(Xte),
           "hypothesis": "features_observaveis_sem_agressor_ensaio_separado",
           "pilot_only": True, "cut_selected": None,
           "artifact_cutoff_date": PILOT_ARTIFACT_CUTOFF,
           "coverage": {d: {"mini_bins_traded": len(s_["mini"]["bins"]),
                            "examples": len(by_date[d][0]),
                            "mini_quality": s_["mini"]["quality"],
                            "full_quality": s_["full"]["quality"]}
                        for d, s_ in sorted(
                            ((s_["date"], s_) for s_ in sessions))},
           "promotion_approved": False, "order_permission": False}
    if not authorize_fit:
        out.update(status="blocked",
                   reason="autorizacao_explicita_do_fit_ausente",
                   fit_executed=False)
        return out
    if min(len(ytr), len(yte)) < 50 or len(set(ytr)) != 2:
        out.update(status="insufficient", fit_executed=False)
        return out
    # Correcao reproduzivel (Galego 7741972066): ler a versao ANTES de
    # substituir a factory; antes sklearn_version saia sempre
    # "fixture-sem-sklearn" mesmo com sklearn real (metadado errado,
    # treino inalterado).
    if estimator_factory is None:
        from sklearn.ensemble import RandomForestClassifier
        import sklearn
        sklearn_version = sklearn.__version__
        estimator_factory = lambda n: RandomForestClassifier(**RF_PARAMS)
    else:
        sklearn_version = "fixture-sem-sklearn"
    model = estimator_factory(len(FEATURE_NAMES))
    model.fit(Xtr, ytr)  # so treino 04-10; embargo 11/teste 14 fora
    probs = [float(p[1]) for p in model.predict_proba(Xte)]
    artifact = export_observable_candidate(
        model, asset=asset, training_dates=split["train_dates"],
        embargo_dates=split["embargo_dates"], test_date=split["test_date"],
        cutoff_date=PILOT_ARTIFACT_CUTOFF,
        data_manifest_sha256=data_manifest_sha256, hypothesis=hypothesis,
        sklearn_version=sklearn_version, config_profile=config_profile)
    load_observable_candidate(artifact, artifact["manifest_sha256"],
                              allow_fixture=config_profile == "fixture")
    step = max(1, len(Xtr) // 200)
    vectors = Xtr[::step][:200]
    parity = parity_observable(
        artifact, vectors,
        [[float(p[0]), float(p[1])] for p in model.predict_proba(vectors)])
    out.update(status="trained", fit_executed=True, rf_params=dict(RF_PARAMS),
               constant_baseline=_metrics(yte, [sum(ytr) / len(ytr)] * len(yte)),
               artifact=artifact,
               artifact_manifest_sha256=artifact["manifest_sha256"],
               parity=parity,
               observable_rf=dict(
                   _metrics(yte, probs),
                   net_markout_sensitivity=[
                       net_markout_directional(meta, probs, asset=asset,
                                               cut=c, slippage_ticks_total=t)
                       for c in CUTS for t in SLIPPAGE_SENSITIVITY_TICKS]))
    return out


def load_sessions_from_manifest(manifest, base_dir):
    """Manifesto auditado (pin ja validado) -> sessoes observaveis."""
    sessions = []
    for sess in manifest["sessions"]:
        built = {}
        for role in ("mini", "full"):
            path = os.path.join(base_dir, sess[role + "_file"])
            raw = open(path, "rb").read()
            if hashlib.sha256(raw).hexdigest() != sess[role + "_sha256"]:
                raise ValueError("hash_arquivo_divergente:" + path)
            rows = json.loads(raw.decode())
            if not isinstance(rows, list):
                raise ValueError("ticks_nao_lista:" + path)
            built[role] = build_observable_bins(
                rows, symbol=sess[role + "_symbol"], role=role,
                shift_seconds=manifest["shift_seconds"],
                hypothesis=manifest["hypothesis"],
                session_date=sess["date"])
        sessions.append({"date": sess["date"], "mini": built["mini"],
                         "full": built["full"]})
    return sessions


def _row(epoch, flags, last, qty):
    return {"time": epoch, "bid": last - .5, "ask": last + .5, "last": last,
            "volume": int(qty), "time_msc": epoch * 1000, "flags": flags,
            "volume_real": float(qty)}


def _fixture_session(day, drift, flip=False):
    # Fixture rotulada: bins a cada 10s por 20 min, preco com drift.
    base = int(datetime(2026, 12, int(day[-2:]), 13, 15,
                        tzinfo=timezone.utc).timestamp())
    mini_rows, full_rows = [], []
    for j in range(120):
        price = 5640.0 + drift * j * 0.5
        buy = 1024 + (88 if flip else 56)
        sell = 1024 + (56 if flip else 88)
        mini_rows.append(_row(base + j * 10 + 1, buy, price, 300))
        mini_rows.append(_row(base + j * 10 + 2, sell, price, 100))
        mini_rows.append(_row(base + j * 10 + 3, 1280 + 120, price, 50))
        full_rows.append(_row(base + j * 10 + 1, buy, price, 150))
    kw = dict(shift_seconds=0, hypothesis="fixture", session_date=day)
    return {"date": day,
            "mini": build_observable_bins(mini_rows, symbol="WDOF27",
                                          role="mini", **kw),
            "full": build_observable_bins(full_rows, symbol="DOLF27",
                                          role="full", **kw)}


def self_test():
    checks = []

    def check(cond, label):
        assert cond, label
        checks.append(label)

    s = _fixture_session("2026-12-09", 1.0)
    X, y, meta = observable_examples(s, asset="WDO")
    check(len(X) > 50 and len(X[0]) == len(FEATURE_NAMES), "features")
    check(all(v == 1 for v in y), "alvo causal sobe")
    # Invariancia ao agressor: inverter BUY/SELL nao muda nada.
    X2, y2, _ = observable_examples(_fixture_session("2026-12-09", 1.0,
                                                     flip=True), asset="WDO")
    check(X == X2 and y == y2, "sem agressor: flip BUY/SELL identico")
    q = s["mini"]["quality"]
    check(q["ambiguous_or_noside_trades_included"] == 120
          and q["trades_in_bins"] == 360, "ambiguo entra como observavel")
    check(s["mini"]["unknown_flags_histogram"], "unknown contado")
    # Piloto 5+embargo+1 em 7 sessoes; <7 recusa.
    dates = ["2026-12-%02d" % d for d in (4, 7, 8, 9, 10, 11, 14)]
    sp = pilot_split(dates)
    check(len(sp["train_dates"]) == 5 and len(sp["embargo_dates"]) == 1
          and sp["test_date"] == "2026-12-14", "piloto 5+embargo+1")
    try:
        pilot_split(dates[:6])
        raise AssertionError("piloto")
    except ValueError:
        pass
    check(True, "piloto exige 7 sessoes")
    sessions = [_fixture_session(d, 1.0 if i % 2 else -1.0)
                for i, d in enumerate(dates)]
    blocked = run_ensaio(sessions, asset="WDO")
    check(blocked["status"] == "blocked" and not blocked["fit_executed"]
          and blocked["cut_selected"] is None, "fit bloqueado")
    # Estimador fixture rotulado (sem sklearn/fit real).
    class _Tree:
        node_count = 3
        children_left = [1, -1, -1]
        children_right = [2, -1, -1]
        feature = [0, -2, -2]
        threshold = [0.0, -2.0, -2.0]
        value = [[[10.0, 10.0]], [[9.0, 1.0]], [[1.0, 9.0]]]

    class _Est:
        tree_ = _Tree()

    class Model:
        classes_ = [0, 1]
        estimators_ = [_Est()]
        n_features_in_ = len(FEATURE_NAMES)

        def get_params(self):
            return dict(RF_PARAMS)

        def fit(self, X, y):
            return self

        def predict_proba(self, X):
            return [[0.1, 0.9] if x[0] > 0 else [0.9, 0.1] for x in X]

    out = run_ensaio(sessions, asset="WDO", authorize_fit=True,
                     estimator_factory=lambda n: Model(),
                     data_manifest_sha256="f" * 64,
                     config_profile="fixture")
    check(out["status"] == "trained" and out["pilot_only"]
          and out["observable_rf"]["n"] == out["test_examples"],
          "ensaio fixture piloto")
    art = out["artifact"]
    check(art["schema"] == EXPORT_SCHEMA
          and art["feature_names"] == list(FEATURE_NAMES)
          and art["training_dates"] == list(PILOT_TRAIN_DATES)
          and art["artifact_cutoff_date"] == "2026-12-10"
          and art["test_date"] == "2026-12-14"
          and out["parity"]["match"], "export 21 features + paridade")
    check(load_observable_candidate(art, art["manifest_sha256"],
                                    allow_fixture=True) is art,
          "pin candidato")
    nm = net_markout_directional(meta, [0.9] * len(meta), asset="WDO",
                                 cut=0.60, slippage_ticks_total=0)
    check(nm["accepted_non_overlapping"] >= 1
          and nm["fee_brl_round_trip"] == 2.40, "markout WDO sem sobrepor")
    print("qf_mt5_observable_features self-test %d/%d OK (sem fit real)"
          % (len(checks), len(checks)))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--manifest")
    ap.add_argument("--expected-manifest-sha256")
    ap.add_argument("--asset", choices=sorted(ECONOMICS))
    ap.add_argument("--output")
    ap.add_argument("--authorize-real-fit", action="store_true")
    ap.add_argument("--artifact-output")
    args = ap.parse_args(argv)
    if args.self_test:
        return self_test()
    if not args.manifest:
        print(json.dumps({"version": ENSAIO_VERSION,
                          "feature_names": FEATURE_NAMES,
                          "pilot": "5 treino + 1 embargo + 1 teste",
                          "fit_requires": "--manifest auditado + pin + "
                          "--authorize-real-fit"}, indent=2,
                         ensure_ascii=False))
        return 0
    if not (args.expected_manifest_sha256 and args.asset):
        print(json.dumps({"status": "blocked",
                          "reason": "pin/asset obrigatorios"}))
        return 2
    manifest = json.load(open(args.manifest))
    validate_data_manifest(manifest, args.expected_manifest_sha256)
    if manifest["asset"] != args.asset:
        print(json.dumps({"status": "blocked", "reason": "asset divergente"}))
        return 2
    if not args.authorize_real_fit:
        print(json.dumps({"status": "blocked",
                          "reason": "autorizacao_explicita_do_fit_ausente",
                          "fit_executed": False,
                          "data_manifest_sha256":
                          manifest["manifest_sha256"]}))
        return 2
    base = os.path.dirname(os.path.abspath(args.manifest))
    sessions = load_sessions_from_manifest(manifest, base)
    report = run_ensaio(sessions, asset=args.asset, authorize_fit=True,
                        data_manifest_sha256=manifest["manifest_sha256"],
                        hypothesis=manifest["hypothesis"])
    report["data_manifest_sha256"] = manifest["manifest_sha256"]
    report["coverage"] = [
        {"date": s["date"],
         "mini_quality": s["mini"]["quality"],
         "full_quality": s["full"]["quality"],
         "mini_unknown": s["mini"]["unknown_flags_histogram"],
         "full_unknown": s["full"]["unknown_flags_histogram"]}
        for s in sessions]
    if args.artifact_output and report.get("artifact"):
        open(args.artifact_output, "wb").write(
            json.dumps(report["artifact"], sort_keys=True).encode())
    blob = json.dumps(report, sort_keys=True).encode()
    if args.output:
        open(args.output, "wb").write(blob)
    print(json.dumps({"status": report["status"], "split": report["split"],
                      "train_examples": report["train_examples"],
                      "test_examples": report["test_examples"],
                      "report_sha256": hashlib.sha256(blob).hexdigest(),
                      "cut_selected": None}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
