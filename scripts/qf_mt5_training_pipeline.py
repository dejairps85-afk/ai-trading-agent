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
WDO: ponto R$10, tick 0.5=R$5, custo R$2.40 (qf_paper_gate);
WIN: ponto R$0.20, tick 5=R$1, custo R$0.51.

Fit SO com authorize_fit=True explicito do chamador; padrao bloqueia
sem importar sklearn nem treinar. Trilha 0x400/lado provedor =
hipotese experimental nao validada: shadow/replay, sem ordens,
sem promocao, pesos Profit intactos.
"""
import argparse, json, math
from datetime import date

from profit_rf_confidence import CUTS, examples, selective
from profit_rf_pilot import END

PIPELINE_VERSION = "qf-mt5-training-pipeline-v1"
ARMS = ("mini_original", "paired_original", "mini_extended", "paired_extended")
RF_PARAMS = {"n_estimators": 100, "max_depth": 4, "min_samples_leaf": 30,
             "random_state": 42, "n_jobs": 2}
ECONOMICS = {"WDO": {"point_brl": 10.0, "tick_brl": 5.0, "fee_brl": 2.40},
             "WIN": {"point_brl": 0.20, "tick_brl": 1.0, "fee_brl": 0.51}}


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


def net_markout(meta, probs, *, asset, cut, slippage_ticks=1):
    """Liquido por aceito (p>=cut) na ordem temporal + drawdown.

    Markout VWAP 10s menos custo/slippage declarados; nao e fill.
    """
    if asset not in ECONOMICS:
        raise ValueError("asset WIN|WDO")
    e = ECONOMICS[asset]
    curve, peak, max_dd, nets = 0.0, 0.0, 0.0, []
    for m, p in zip(meta, probs):
        if p < cut:
            continue
        net = (m["side"] * (m["exit_vwap"] - m["entry_vwap"]) * e["point_brl"]
               - e["fee_brl"] - slippage_ticks * e["tick_brl"])
        nets.append(net)
        curve += net
        peak = max(peak, curve)
        max_dd = max(max_dd, peak - curve)
    return {"cut": cut, "accepted": len(nets),
            "net_brl": curve, "mean_net_brl": curve / len(nets) if nets else None,
            "max_drawdown_brl": max_dd,
            "fee_brl": e["fee_brl"], "slippage_ticks": slippage_ticks,
            "note": "markout VWAP 10s, nao fill/PnL executavel"}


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
                        net_markout_by_cut=[net_markout(
                            test_meta, probs, asset=asset, cut=c)
                            for c in CUTS])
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


def _fixture_session(day, drift):
    # Fixture rotulada: 1 candidato BUY k=36900, VWAP 5640 -> 5640+drift.
    mini = {36900: [300, 100, 300, 0]}
    full = {36900: [500, 200, 500, 0]}
    prices = {36911: [5640.0 * 10, 10], 36921: [(5640.0 + drift) * 10, 10]}
    return {"date": day, "mini_bins": mini, "full_bins": full, "prices": prices}


def self_test():
    rows, meta, cov = session_examples(_fixture_session("2026-12-09", 1.0))
    assert len(rows) == 1 and rows[0][-1] == 1 and meta[0]["side"] == 1
    assert len(rows[0][0]) == 4 and len(rows[0][3]) == 27  # bracos originais
    splits = walk_forward_splits(
        ["2026-12-0" + str(d) for d in range(1, 9)],
        min_train_sessions=5, embargo_sessions=1)
    assert len(splits) == 2
    assert splits[0]["test_date"] == "2026-12-07"
    assert splits[0]["embargo_dates"] == ["2026-12-06"]
    assert max(splits[0]["train_dates"]) < splits[0]["embargo_dates"][0]
    try:
        walk_forward_splits(["2026-12-02", "2026-12-01"])
        raise AssertionError("ordem obrigatoria")
    except ValueError:
        pass
    # Custos: +1 ponto WDO = R$10 - 2.40 - 1 tick R$5 = R$2.60.
    nm = net_markout(meta, [0.9], asset="WDO", cut=0.60)
    assert nm["accepted"] == 1 and abs(nm["net_brl"] - 2.60) < 1e-9, nm
    assert net_markout(meta, [0.5], asset="WDO", cut=0.60)["accepted"] == 0
    # Sem autorizacao: bloqueado, nenhum fit (nem sintetico).
    blocked = evaluate_split(rows, rows, meta, asset="WDO")
    assert blocked["status"] == "blocked" and not blocked["fit_executed"]
    sessions = [_fixture_session("2026-12-0" + str(d), 1.0 if d % 2 else -1.0)
                for d in range(1, 9)]
    out = run_pipeline(sessions, asset="WDO", min_train_sessions=5)
    assert out["fit_executed"] is False and len(out["splits"]) == 2
    assert all(s["evaluation"]["status"] == "blocked" for s in out["splits"])
    print("qf_mt5_training_pipeline self-test 8/8 OK (sem fit)")
    return 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if args.self_test:
        raise SystemExit(self_test())
    print(json.dumps({"version": PIPELINE_VERSION, "arms": ARMS,
                      "rf_params": RF_PARAMS, "economics": ECONOMICS,
                      "fit_requires": "authorize_fit=True explicito"},
                     indent=2, ensure_ascii=False))
