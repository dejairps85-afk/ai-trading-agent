#!/usr/bin/env python3
"""Pipeline de treinamento temporal MT5 (Chat 7738918795), SEM fit aqui.

Reutiliza alvo/features originais QF008 (profit_rf_confidence.examples:
candidato mini |d|*5>=total, decisao k+11, alvo VWAP k+11->k+21 na
direcao original, 4 bracos base/history). Splits temporais expansivos
por sessao com embargo, sem leakage: treino estritamente anterior ao
teste, sessao de teste nunca no treino, datas ordenadas e unicas.
Baseline constante (prevalencia do treino) + RF original
(100 arvores, depth 4, leaf 30, seed 42) + cortes seletivos originais
0.60-0.75 (aceita so direcao original, nunca inverte).

Custos/markout: resultado liquido por candidato aceito =
side*(VWAP_saida-VWAP_entrada)*valor_ponto - custo_ida_volta
- slippage_ticks*valor_tick, com drawdown da curva acumulada na
ordem temporal. E markout de 10s, NAO fill/PnL executavel; sem
politica de saida aprovada alem da janela original do alvo.
WDO: ponto R$10, tick 0.5=R$5, custo R$2.40 ida/volta;
WIN: ponto R$0.20, tick 5=R$1, custo R$1.00 ida/volta (titular,
Chat 7739047297). Slippage declarado como TOTAL ida+volta em ticks,
com sensibilidade 0/1/2 ticks. PnL/DD de markout SEM sobrepor
posicoes: posicao ocupa [k+11,k+21) na sessao; aceito sobreposto e
contado e pulado. Avaliacao de alvo != simulacao com politica de
saida. Ajuste final separado com exportacao pinada (schema
qf008-rf-classifier-v1) + paridade sklearn vs export; CLI exige
manifesto de dados auditado com pin externo e data de corte
explicita; selecao de corte separada da avaliacao (cut_selected=None,
nunca escolher corte pelo teste).

Fit SO com authorize_fit=True explicito do chamador; padrao bloqueia
sem importar sklearn nem treinar. Trilha 0x400/lado provedor =
hipotese experimental nao validada: shadow/replay, sem ordens,
sem promocao, pesos Profit intactos.
"""
import argparse, hashlib, json, math, os, sys
from datetime import date

from profit_rf_confidence import CUTS, examples, selective
from profit_rf_pilot import END

PIPELINE_VERSION = "qf-mt5-training-pipeline-v2"
DATA_MANIFEST_SCHEMA = "qf-mt5-audited-data-manifest-v1"
SLIPPAGE_SENSITIVITY_TICKS = (0, 1, 2)
ARMS = ("mini_original", "paired_original", "mini_extended", "paired_extended")
RF_PARAMS = {"n_estimators": 100, "max_depth": 4, "min_samples_leaf": 30,
             "random_state": 42, "n_jobs": 2}
ECONOMICS = {"WDO": {"point_brl": 10.0, "tick_brl": 5.0, "fee_brl": 2.40},
             "WIN": {"point_brl": 0.20, "tick_brl": 1.0, "fee_brl": 1.00}}


def session_examples(session):
    """Sessao {date, mini_bins, full_bins, prices} -> linhas + meta.

    prices: {segundo: [soma(preco*qtd), soma(qtd)]} (build_bins).
    Meta alinhada 1:1 com examples() original: k, side, VWAP entrada
    (k+11) e saida (k+21); divergencia de contagem = erro, nao ajuste.
    """
    mini, full, prices = session["mini_bins"], session["full_bins"], session["prices"]
    rows, cov = examples(full, mini, prices)
    meta = []
    for k, a in sorted(mini.items()):
        d, v = a[0] - a[1], a[0] + a[1]
        if abs(d) * 5 < v or k + 21 >= END:
            continue
        if k not in full or k + 11 not in prices or k + 21 not in prices:
            continue
        p, q = prices[k + 11]
        r, s = prices[k + 21]
        meta.append({"date": session["date"], "k": int(k),
                     "side": 1 if d > 0 else -1,
                     "entry_vwap": p / q, "exit_vwap": r / s})
    if len(meta) != len(rows):
        raise ValueError("meta desalinhada de examples original")
    for row, m in zip(rows, meta):
        if row[-1] != int(m["side"] * (m["exit_vwap"] - m["entry_vwap"]) > 0):
            raise ValueError("alvo divergente do original")
    return rows, meta, cov


def walk_forward_splits(dates, *, min_train_sessions=5, embargo_sessions=1):
    """Splits expansivos: teste = 1 sessao; embargo entre treino/teste."""
    ds = [date.fromisoformat(d) for d in dates]
    if len(set(ds)) != len(ds) or ds != sorted(ds):
        raise ValueError("datas unicas e ordenadas obrigatorias")
    if min_train_sessions < 1 or embargo_sessions < 0:
        raise ValueError("min_train>=1, embargo>=0")
    splits = []
    for i in range(min_train_sessions + embargo_sessions, len(ds)):
        train = [d.isoformat() for d in ds[:i - embargo_sessions]]
        splits.append({"train_dates": train,
                       "embargo_dates": [d.isoformat()
                                         for d in ds[i - embargo_sessions:i]],
                       "test_date": ds[i].isoformat()})
    return splits


def _metrics(labels, probs):
    n = len(labels)
    eps = 1e-15
    return {
        "n": n, "positive_rate": sum(labels) / n,
        "accuracy": sum(int((p >= .5) == bool(y))
                        for y, p in zip(labels, probs)) / n,
        "brier": sum((p - y) ** 2 for y, p in zip(labels, probs)) / n,
        "log_loss": -sum(y * math.log(max(p, eps))
                         + (1 - y) * math.log(max(1 - p, eps))
                         for y, p in zip(labels, probs)) / n,
        "selective": selective(labels, probs)}


def net_markout(meta, probs, *, asset, cut, slippage_ticks_total=1):
    """Liquido por aceito SEM sobrepor posicoes + drawdown.

    Posicao ocupa [k+11, k+21) da sessao (janela do alvo); aceito que
    sobrepoe posicao aberta e contado em skipped_overlap e pulado,
    nunca somado ao PnL/DD. slippage_ticks_total = total ida+volta.
    Markout VWAP 10s menos custo/slippage; nao e fill nem backtest
    executavel nem politica de saida.
    """
    if asset not in ECONOMICS:
        raise ValueError("asset WIN|WDO")
    if slippage_ticks_total not in SLIPPAGE_SENSITIVITY_TICKS:
        raise ValueError("slippage_ticks_total em (0,1,2)")
    e = ECONOMICS[asset]
    order = sorted(range(len(meta)),
                   key=lambda i: (meta[i]["date"], meta[i]["k"]))
    curve = peak = max_dd = 0.0
    nets, skipped, busy_until = [], 0, {}
    for i in order:
        m, p = meta[i], probs[i]
        if p < cut:
            continue
        start, end = m["k"] + 11, m["k"] + 21
        if start < busy_until.get(m["date"], -1):
            skipped += 1
            continue
        busy_until[m["date"]] = end
        net = (m["side"] * (m["exit_vwap"] - m["entry_vwap"]) * e["point_brl"]
               - e["fee_brl"] - slippage_ticks_total * e["tick_brl"])
        nets.append(net)
        curve += net
        peak = max(peak, curve)
        max_dd = max(max_dd, peak - curve)
    return {"cut": cut, "accepted_non_overlapping": len(nets),
            "skipped_overlap": skipped,
            "net_brl": curve,
            "mean_net_brl": curve / len(nets) if nets else None,
            "max_drawdown_brl": max_dd,
            "fee_brl_round_trip": e["fee_brl"],
            "slippage_ticks_total": slippage_ticks_total,
            "slippage_brl_total": slippage_ticks_total * e["tick_brl"],
            "note": "markout VWAP 10s sem sobrepor posicoes; nao fill/backtest"}


def net_markout_sensitivity(meta, probs, *, asset):
    """Todos os cortes pre-registrados x slippage 0/1/2 ticks total.

    Reporta tudo; cut_selected continua None (selecao de corte e
    separada da avaliacao, nunca pelo resultado do teste).
    """
    return {"cut_selected": None,
            "by_cut_and_slippage": [
                net_markout(meta, probs, asset=asset, cut=c,
                            slippage_ticks_total=t)
                for c in CUTS for t in SLIPPAGE_SENSITIVITY_TICKS]}


def evaluate_split(train_rows, test_rows, test_meta, *, asset,
                   authorize_fit=False):
    """Baseline + RF original por braco; bloqueado sem authorize_fit."""
    if not authorize_fit:
        return {"status": "blocked",
                "reason": "autorizacao_explicita_do_fit_ausente",
                "fit_executed": False, "train": len(train_rows),
                "test": len(test_rows)}
    from sklearn.ensemble import RandomForestClassifier
    y = [r[-1] for r in train_rows]
    z = [r[-1] for r in test_rows]
    if min(len(y), len(z)) < 50 or len(set(y)) != 2:
        return {"status": "insufficient", "train": len(y), "test": len(z),
                "fit_executed": False}
    out = {"status": "trained", "fit_executed": True, "train": len(y),
           "test": len(z), "rf_params": dict(RF_PARAMS),
           "constant_baseline": _metrics(z, [sum(y) / len(y)] * len(z))}
    for i, arm in enumerate(ARMS):
        model = RandomForestClassifier(**RF_PARAMS)
        model.fit([r[i] for r in train_rows], y)
        probs = [float(p) for p in model.predict_proba(
            [r[i] for r in test_rows])[:, 1]]
        out[arm] = dict(_metrics(z, probs),
                        net_markout_sensitivity=net_markout_sensitivity(
                            test_meta, probs, asset=asset))
    out["promotion_approved"] = False
    out["order_permission"] = False
    return out


def run_pipeline(sessions, *, asset, authorize_fit=False,
                 min_train_sessions=5, embargo_sessions=1):
    """Sessoes ordenadas -> splits + avaliacao por sessao de teste."""
    by_date = {}
    for s in sessions:
        if s["date"] in by_date:
            raise ValueError("sessao duplicada")
        by_date[s["date"]] = session_examples(s)
    dates = sorted(by_date)
    results = []
    for split in walk_forward_splits(
            dates, min_train_sessions=min_train_sessions,
            embargo_sessions=embargo_sessions):
        train_rows = [r for d in split["train_dates"] for r in by_date[d][0]]
        test_rows, test_meta, cov = by_date[split["test_date"]]
        results.append(dict(split, coverage=cov,
                            evaluation=evaluate_split(
                                train_rows, test_rows, test_meta,
                                asset=asset, authorize_fit=authorize_fit)))
    return {"version": PIPELINE_VERSION, "asset": asset,
            "hypothesis": "lado_provedor_0x400_nao_validado_shadow_replay",
            "fit_executed": any(r["evaluation"].get("fit_executed")
                                for r in results),
            "promotion_approved": False, "order_permission": False,
            "splits": results}


def _canonical_sha256(obj):
    blob = json.dumps(obj, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=True).encode()
    return hashlib.sha256(blob).hexdigest()


def validate_data_manifest(manifest, expected_sha256):
    """Manifesto de dados MT5 auditado, pin EXTERNO obrigatorio.

    Schema qf-mt5-audited-data-manifest-v1: asset, profile_version,
    shift_seconds (int), hypothesis rotulada, sessions ordenadas
    [{date, mini_symbol, full_symbol, mini_file, full_file,
    mini_sha256, full_sha256}]. Hash autocontido + pin externo;
    divergencia = erro, nunca ajuste.
    """
    if not isinstance(manifest, dict) or \
            manifest.get("schema") != DATA_MANIFEST_SCHEMA:
        raise ValueError("schema_manifesto_invalido")
    body = {k: v for k, v in manifest.items() if k != "manifest_sha256"}
    if _canonical_sha256(body) != manifest.get("manifest_sha256"):
        raise ValueError("manifest_sha256_autocontido_divergente")
    if expected_sha256 != manifest["manifest_sha256"]:
        raise ValueError("pin_externo_manifesto_divergente")
    if manifest.get("asset") not in ECONOMICS:
        raise ValueError("asset_invalido")
    if type(manifest.get("shift_seconds")) is not int or \
            not str(manifest.get("hypothesis", "")).strip():
        raise ValueError("shift/hipotese_obrigatorios")
    if not str(manifest.get("profile_version", "")).strip():
        raise ValueError("profile_version_obrigatoria")
    sessions = manifest.get("sessions")
    if not isinstance(sessions, list) or not sessions:
        raise ValueError("sessoes_ausentes")
    dates = []
    for sess in sessions:
        d = date.fromisoformat(sess["date"]).isoformat()
        if d != sess["date"]:
            raise ValueError("data_sessao_invalida")
        dates.append(d)
        for key in ("mini_symbol", "full_symbol", "mini_file", "full_file",
                    "mini_sha256", "full_sha256"):
            if not str(sess.get(key, "")).strip():
                raise ValueError("campo_sessao_ausente:" + key)
        for key in ("mini_sha256", "full_sha256"):
            v = sess[key]
            if len(v) != 64 or any(c not in "0123456789abcdef" for c in v):
                raise ValueError("sha256_sessao_invalido:" + key)
    if dates != sorted(dates) or len(set(dates)) != len(dates):
        raise ValueError("datas_unicas_ordenadas_obrigatorias")
    return manifest


def load_sessions_from_manifest(manifest, base_dir):
    """Le arquivos JSON de ticks do manifesto (hash conferido por
    arquivo) e monta sessoes via build_bins do perfil v2."""
    from qf_mt5_data_profile import build_bins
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
            built[role] = build_bins(
                rows, symbol=sess[role + "_symbol"], role=role,
                shift_seconds=manifest["shift_seconds"],
                hypothesis=manifest["hypothesis"],
                session_date=sess["date"])
        sessions.append({"date": sess["date"],
                         "mini_bins": built["mini"]["bins"],
                         "full_bins": built["full"]["bins"],
                         "prices": built["mini"]["prices"],
                         "quality_mini": built["mini"]["quality"],
                         "quality_full": built["full"]["quality"]})
    return sessions


def final_fit_export(sessions, *, asset, cutoff_date,
                     data_manifest_sha256, authorize_fit=False,
                     estimator_factory=None, config_profile="research",
                     parity_max_vectors=200):
    """Ajuste FINAL separado (nao descarta estimadores) + export pinado.

    Treina so sessoes <= cutoff_date (explicita); sessoes posteriores
    sao excluidas e reportadas (avaliacao prospectiva separada).
    Exporta os 4 bracos schema qf008-rf-classifier-v1 reutilizando
    qf008_reproduction_prep.export_forest, com pin manifest_sha256
    por braco e paridade predict_proba export vs estimador
    (tol 1e-12) em ate parity_max_vectors vetores deterministicos.
    cut_selected=None; sem promocao/ordem. Bloqueado sem
    authorize_fit=True (nenhum fit, nem importa sklearn).
    estimator_factory(arm, n_features) so para fixture rotulada.
    """
    cutoff = date.fromisoformat(cutoff_date).isoformat()
    if cutoff != cutoff_date:
        raise ValueError("cutoff_date ISO obrigatoria")
    train_sessions = [s for s in sessions if s["date"] <= cutoff]
    excluded = [s["date"] for s in sessions if s["date"] > cutoff]
    if not authorize_fit:
        return {"status": "blocked",
                "reason": "autorizacao_explicita_do_fit_ausente",
                "fit_executed": False, "cutoff_date": cutoff,
                "training_dates": [s["date"] for s in train_sessions],
                "excluded_after_cutoff": excluded}
    rows = []
    for sess in sorted(train_sessions, key=lambda s: s["date"]):
        rows.extend(session_examples(sess)[0])
    y = [r[-1] for r in rows]
    if len(y) < 50 or len(set(y)) != 2:
        return {"status": "insufficient", "fit_executed": False,
                "examples": len(y), "cutoff_date": cutoff,
                "excluded_after_cutoff": excluded}
    from qf008_reproduction_prep import (export_forest, parity_check,
                                          load_classifier_manifest)
    if estimator_factory is None:
        from sklearn.ensemble import RandomForestClassifier
        import sklearn
        sklearn_version = sklearn.__version__
        estimator_factory = lambda arm, n: RandomForestClassifier(**RF_PARAMS)
    else:
        sklearn_version = "fixture-sem-sklearn"
    artifacts, parity = {}, {}
    for i, arm in enumerate(ARMS):
        X = [r[i] for r in rows]
        model = estimator_factory(arm, len(X[0]))
        model.fit(X, y)
        manifest = export_forest(
            model, asset=asset, arm=arm,
            training_dates=[s["date"] for s in
                            sorted(train_sessions, key=lambda s: s["date"])],
            data_manifest_sha256=data_manifest_sha256,
            sklearn_version=sklearn_version, config_profile=config_profile)
        load_classifier_manifest(manifest, manifest["manifest_sha256"],
                                 allow_fixture=config_profile == "fixture")
        step = max(1, len(X) // parity_max_vectors)
        vectors = X[::step][:parity_max_vectors]
        expected = [[float(p[0]), float(p[1])]
                    for p in model.predict_proba(vectors)]
        parity[arm] = parity_check(manifest, vectors, expected)
        artifacts[arm] = manifest
    return {"status": "trained_exported", "fit_executed": True,
            "asset": asset, "cutoff_date": cutoff,
            "training_dates": artifacts[ARMS[0]]["training_dates"],
            "excluded_after_cutoff": excluded, "examples": len(y),
            "data_manifest_sha256": data_manifest_sha256,
            "pins": {arm: artifacts[arm]["manifest_sha256"]
                     for arm in ARMS},
            "parity": parity, "artifacts": artifacts,
            "cut_selected": None, "promotion_approved": False,
            "order_permission": False,
            "note": "paridade valida serializacao, nao desempenho"}



def _fixture_session(day, drift):
    # Fixture rotulada: 1 candidato BUY k=36900, VWAP 5640 -> 5640+drift.
    mini = {36900: [300, 100, 300, 0]}
    full = {36900: [500, 200, 500, 0]}
    prices = {36911: [5640.0 * 10, 10], 36921: [(5640.0 + drift) * 10, 10]}
    return {"date": day, "mini_bins": mini, "full_bins": full, "prices": prices}


def _fixture_estimator(n_features):
    """Estimador fixture rotulado (sem sklearn/fit real): 1 stump."""
    class Tree:
        node_count = 3
        children_left = [1, -1, -1]
        children_right = [2, -1, -1]
        feature = [0, -2, -2]
        threshold = [0.5, -2.0, -2.0]
        value = [[[10.0, 10.0]], [[9.0, 1.0]], [[1.0, 9.0]]]
    class Est:
        tree_ = Tree()
    class Model:
        classes_ = [0, 1]
        estimators_ = [Est()]
        n_features_in_ = n_features
        def get_params(self):
            return dict(RF_PARAMS)
        def fit(self, X, y):
            return self
        def predict_proba(self, X):
            return [[0.9, 0.1] if x[0] <= 0.5 else [0.1, 0.9] for x in X]
    return Model()


def self_test():
    checks = []
    def check(cond, label):
        assert cond, label
        checks.append(label)
    rows, meta, cov = session_examples(_fixture_session("2026-12-09", 1.0))
    check(len(rows) == 1 and rows[0][-1] == 1 and meta[0]["side"] == 1,
          "alvo/meta")
    check(len(rows[0][0]) == 4 and len(rows[0][3]) == 27, "bracos")
    splits = walk_forward_splits(
        ["2026-12-0" + str(d) for d in range(1, 9)],
        min_train_sessions=5, embargo_sessions=1)
    check(len(splits) == 2 and splits[0]["embargo_dates"] == ["2026-12-06"],
          "embargo")
    # WDO +1pt: 10 - 2.40 - 1 tick total R$5 = 2.60; slippage 0 = 7.60.
    nm = net_markout(meta, [0.9], asset="WDO", cut=0.60)
    check(abs(nm["net_brl"] - 2.60) < 1e-9, "custo WDO")
    check(abs(net_markout(meta, [0.9], asset="WDO", cut=0.60,
                          slippage_ticks_total=0)["net_brl"] - 7.60) < 1e-9,
          "sensibilidade slippage")
    # WIN +5pts: 5*0.20=1 - custo R$1 ida/volta - 1 tick R$1 = -1.
    win_meta = [dict(meta[0], entry_vwap=100000.0, exit_vwap=100005.0)]
    check(abs(net_markout(win_meta, [0.9], asset="WIN", cut=0.60)
              ["net_brl"] + 1.0) < 1e-9, "custo WIN R$1")
    # Sobreposicao: k e k+5 aceitos -> 1 posicao, 1 pulado.
    over = [dict(meta[0], k=36900), dict(meta[0], k=36905),
            dict(meta[0], k=36910)]
    nm2 = net_markout(over, [0.9, 0.9, 0.9], asset="WDO", cut=0.60)
    check(nm2["accepted_non_overlapping"] == 2
          and nm2["skipped_overlap"] == 1, "sem sobrepor posicoes")
    sens = net_markout_sensitivity(meta, [0.9], asset="WDO")
    check(sens["cut_selected"] is None
          and len(sens["by_cut_and_slippage"]) == len(CUTS) * 3,
          "sensibilidade cortes x slippage")
    blocked = evaluate_split(rows, rows, meta, asset="WDO")
    check(blocked["status"] == "blocked" and not blocked["fit_executed"],
          "fit bloqueado")
    sessions = [_fixture_session("2026-12-0" + str(d), 1.0 if d % 2 else -1.0)
                for d in range(1, 9)]
    out = run_pipeline(sessions, asset="WDO", min_train_sessions=5)
    check(out["fit_executed"] is False and len(out["splits"]) == 2,
          "pipeline sem fit")
    # Manifesto auditado: pin externo + adulteracao detectada.
    manifest = {"schema": DATA_MANIFEST_SCHEMA, "asset": "WDO",
                "profile_version": "qf-mt5-data-profile-v2",
                "shift_seconds": 0, "hypothesis": "fixture",
                "sessions": [{"date": "2026-12-09",
                              "mini_symbol": "WDOF27",
                              "full_symbol": "DOLF27",
                              "mini_file": "m.json", "full_file": "f.json",
                              "mini_sha256": "a" * 64,
                              "full_sha256": "b" * 64}]}
    manifest["manifest_sha256"] = _canonical_sha256(manifest)
    validate_data_manifest(manifest, manifest["manifest_sha256"])
    check(True, "manifesto pin ok")
    for bad_pin in ("c" * 64,):
        try:
            validate_data_manifest(manifest, bad_pin)
            raise AssertionError("pin")
        except ValueError:
            pass
    tampered = dict(manifest, shift_seconds=-10800)
    try:
        validate_data_manifest(tampered, manifest["manifest_sha256"])
        raise AssertionError("adulterado")
    except ValueError:
        pass
    check(True, "manifesto pin/adulteracao rejeitados")
    # Ajuste final: bloqueado sem autorizacao; fixture export+paridade.
    def multi(day, drift):
        mini, full, prices = {}, {}, {}
        for j in range(10):
            k = 36900 + j * 100
            mini[k] = [300, 100, 300, 0]
            full[k] = [500, 200, 500, 0]
            prices[k + 11] = [5640.0 * 10, 10]
            prices[k + 21] = [(5640.0 + drift) * 10, 10]
        return {"date": day, "mini_bins": mini, "full_bins": full,
                "prices": prices}
    big = [multi("2026-12-%02d" % d, 1.0 if d % 2 else -1.0)
           for d in range(1, 13)]
    fb = final_fit_export(big, asset="WDO", cutoff_date="2026-12-11",
                          data_manifest_sha256=manifest["manifest_sha256"])
    check(fb["status"] == "blocked" and not fb["fit_executed"]
          and fb["excluded_after_cutoff"], "final bloqueado + corte")
    ff = final_fit_export(
        big, asset="WDO", cutoff_date="2026-12-11",
        data_manifest_sha256=manifest["manifest_sha256"],
        authorize_fit=True, config_profile="fixture",
        estimator_factory=lambda arm, n: _fixture_estimator(n))
    check(ff["status"] == "trained_exported" and ff["cut_selected"] is None
          and set(ff["pins"]) == set(ARMS)
          and all(ff["parity"][a]["match"] for a in ARMS)
          and max(ff["training_dates"]) <= "2026-12-11",
          "final fixture export pinado + paridade")
    print("qf_mt5_training_pipeline self-test %d/%d OK (sem fit real)"
          % (len(checks), len(checks)))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--manifest")
    ap.add_argument("--expected-manifest-sha256")
    ap.add_argument("--cutoff-date")
    ap.add_argument("--asset", choices=sorted(ECONOMICS))
    ap.add_argument("--output-dir")
    ap.add_argument("--authorize-real-fit", action="store_true")
    args = ap.parse_args(argv)
    if args.self_test:
        return self_test()
    if not args.manifest:
        print(json.dumps({"version": PIPELINE_VERSION, "arms": ARMS,
                          "rf_params": RF_PARAMS, "economics": ECONOMICS,
                          "slippage_sensitivity_ticks_total":
                          SLIPPAGE_SENSITIVITY_TICKS,
                          "fit_requires": "--manifest auditado + pin + "
                          "--cutoff-date + --authorize-real-fit"},
                         indent=2, ensure_ascii=False))
        return 0
    if not (args.expected_manifest_sha256 and args.cutoff_date
            and args.asset and args.output_dir):
        print(json.dumps({"status": "blocked",
                          "reason": "pin/cutoff/asset/output obrigatorios"}))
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
                          "cutoff_date": args.cutoff_date,
                          "data_manifest_sha256":
                          manifest["manifest_sha256"]}))
        return 2
    base = os.path.dirname(os.path.abspath(args.manifest))
    sessions = load_sessions_from_manifest(manifest, base)
    report = run_pipeline(sessions, asset=args.asset, authorize_fit=True)
    final = final_fit_export(
        sessions, asset=args.asset, cutoff_date=args.cutoff_date,
        data_manifest_sha256=manifest["manifest_sha256"],
        authorize_fit=True)
    os.makedirs(args.output_dir, exist_ok=True)
    artifacts = final.pop("artifacts", {})
    for arm, art in artifacts.items():
        path = os.path.join(args.output_dir, "mt5-%s-%s.json"
                            % (args.asset.lower(), arm))
        blob = json.dumps(art, sort_keys=True).encode()
        open(path, "wb").write(blob)
        final.setdefault("artifact_files", {})[arm] = {
            "file": os.path.basename(path),
            "file_sha256": hashlib.sha256(blob).hexdigest(),
            "pin": art["manifest_sha256"]}
    out = {"version": PIPELINE_VERSION, "asset": args.asset,
           "cutoff_date": args.cutoff_date,
           "data_manifest_sha256": manifest["manifest_sha256"],
           "walk_forward": report, "final_fit": final,
           "cut_selected": None, "promotion_approved": False,
           "order_permission": False}
    path = os.path.join(args.output_dir, "mt5-training-report.json")
    blob = json.dumps(out, sort_keys=True).encode()
    open(path, "wb").write(blob)
    print(json.dumps({"status": final["status"], "report": path,
                      "report_sha256": hashlib.sha256(blob).hexdigest(),
                      "pins": final.get("pins"),
                      "parity_match": {a: final["parity"][a]["match"]
                                       for a in ARMS}
                      if final.get("parity") else None,
                      "cut_selected": None}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
