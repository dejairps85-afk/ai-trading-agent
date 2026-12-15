#!/usr/bin/env python3
"""Comparador de paridade features MQL5 x Python (Chat 7749142085).

Porte causal em mt5/QF_CausalFeatures.mqh (observavel 21; bracos
QF008 4/7/14/27; bins 10s; aquecimento; candidatos; abstencoes).
Este comparador e a verificacao independente: recomputa os vetores
esperados com os modulos Python originais a partir dos MESMOS ticks
(JSON mini/cheio) e confronta o CSV emitido pelo MQL5
(k,track,side,abstain,f0,...; track=observable|mini_original|
paired_original|mini_extended|paired_extended), por bin/feature/lado.

Tolerancias explicitas: lado/abstencao e posicoes discretas das
features (lado, mascaras history, persistencia) EXATOS (==), sem
tolerancia; demais features |mql5-python| <= tol_abs (padrao 1e-12)
OU rel <= tol_rel
(padrao 1e-12); probabilidades (fora daqui) tol 1e-12. Lote vazio,
NaN/inf, duplicata, cobertura divergente (faltante/extra) reprovam.
Sem fit, sem pesos, sem ordens; nao e backtest de fluxo.
"""
import argparse, csv, json, math
from datetime import date, datetime, timezone

from profit_rf_pilot import START, END
from qf_mt5_data_profile import build_bins, candidates, feature_vectors
from qf_mt5_observable_features import (FEATURE_NAMES, TICK, _features,
                                        build_observable_bins)

VERSION = "qf-mt5-mql5-feature-parity-v3"
TRACKS = ("observable", "mini_original", "paired_original",
          "mini_extended", "paired_extended")
ARM_LEN = {"observable": 21, "mini_original": 4, "paired_original": 7,
           "mini_extended": 14, "paired_extended": 27}
# Codigos ENUM_QF_ABSTAIN do .mqh
# Posicoes discretas: igualdade exata, nunca tolerancia (Galego
# 7749371926). Contagens/volumes brutos nao viajam no CSV de
# features: sao inteiros no .mqh e conferidos via quality/funil.
EXACT_INDICES = {"observable": frozenset(),
                 "mini_original": frozenset({3}),
                 "paired_original": frozenset({3}),
                 "mini_extended": frozenset({3, 5, 9, 13}),
                 "paired_extended": frozenset({3, 5, 9, 13, 18, 22, 26})}
ABSTAIN = {"ok": 0, "bin_not_closed": 1, "no_mini_bin": 2,
           "not_candidate": 3, "missing_full": 4, "end_of_window": 5,
           "missing_endpoint": 6, "bad_k": 7}


def expected_vectors(mini_rows, full_rows, *, asset, mini_symbol,
                     full_symbol, shift_seconds, hypothesis, session_date):
    """Ticks -> {(k,track): (side, abstain_code, features|None)}.

    Universo: todo bin k da janela com bin mini (com lado ou
    observavel) e k+21<END, mais candidatos; abstencoes esperadas
    (not_candidate/missing_full/no_mini_bin) entram como linhas.
    Endpoint k+11/k+21 e avaliacao pos-desfecho: reportado a parte,
    nao abstem a feature (decisao causal em k+11).
    """
    if asset not in TICK:
        raise ValueError("asset WIN|WDO")
    kw = dict(shift_seconds=shift_seconds, hypothesis=hypothesis,
              session_date=session_date)
    sided_mini = build_bins(mini_rows, symbol=mini_symbol, role="mini", **kw)
    sided_full = build_bins(full_rows, symbol=full_symbol, role="full", **kw)
    obs_mini = build_observable_bins(mini_rows, symbol=mini_symbol,
                                     role="mini", **kw)
    obs_full = build_observable_bins(full_rows, symbol=full_symbol,
                                     role="full", **kw)
    cand = candidates(sided_mini["bins"])
    out, endpoints = {}, {}
    ks = sorted(set(sided_mini["bins"]) | set(obs_mini["bins"]))
    for k in ks:
        if k + 21 >= END:
            continue
        # Observavel 21
        x = _features(obs_mini["bins"], obs_full["bins"], k, TICK[asset])
        out[(k, "observable")] = (0, ABSTAIN["ok"], x) if x is not None else \
            (0, ABSTAIN["no_mini_bin"], None)
        # Bracos QF008: so candidatos geram vetor
        side = cand.get(k)
        for track in TRACKS[1:]:
            if k not in sided_mini["bins"]:
                out[(k, track)] = (0, ABSTAIN["no_mini_bin"], None)
            elif side is None:
                out[(k, track)] = (0, ABSTAIN["not_candidate"], None)
            else:
                v = feature_vectors(sided_mini["bins"], sided_full["bins"],
                                    k, side)[track]
                out[(k, track)] = (side, ABSTAIN["ok"], v) if v is not None \
                    else (side, ABSTAIN["missing_full"], None)
        endpoints[k] = {
            "sided_endpoint": (k + 11 in sided_mini["prices"]
                               and k + 21 in sided_mini["prices"]),
            "observable_endpoint": (k + 11 in obs_mini["prices"]
                                    and k + 21 in obs_mini["prices"])}
    quality = {"sided_mini": sided_mini["quality"],
               "sided_full": sided_full["quality"],
               "observable_mini": obs_mini["quality"],
               "observable_full": obs_full["quality"],
               "candidates": len(cand), "bins": len(ks)}
    return out, endpoints, quality


def parse_mql5_csv(text):
    rows = {}
    for rec in csv.reader(text.strip().splitlines()):
        if not rec or rec[0].startswith("#"):
            continue
        if len(rec) < 4:
            raise ValueError("linha CSV curta: %r" % rec)
        k, track, side, abstain = int(rec[0]), rec[1], int(rec[2]), int(rec[3])
        if track not in ARM_LEN:
            raise ValueError("track desconhecida: %s" % track)
        feats = [float(v) for v in rec[4:]]
        if abstain == ABSTAIN["ok"] and len(feats) != ARM_LEN[track]:
            raise ValueError("comprimento %s k=%d: %d != %d"
                             % (track, k, len(feats), ARM_LEN[track]))
        if any(not math.isfinite(v) for v in feats):
            raise ValueError("feature nao finita k=%d %s" % (k, track))
        if (k, track) in rows:
            raise ValueError("duplicata k=%d %s" % (k, track))
        rows[(k, track)] = (side, abstain, feats or None)
    if not rows:
        raise ValueError("lote MQL5 vazio")
    return rows


def compare(expected, got, *, tol_abs=1e-12, tol_rel=1e-12,
            allow_extra=False):
    # allow_extra: grade completa do leitor MQL5 (QF_EmitAllVectors);
    # extras sao reportados, faltantes/divergentes seguem reprovando.
    for tol in (tol_abs, tol_rel):
        if isinstance(tol, bool) or not math.isfinite(tol) or tol <= 0:
            raise ValueError("tolerancia invalida")
    if not expected or not got:
        raise ValueError("lote vazio")
    missing = sorted(set(expected) - set(got))
    extra = sorted(set(got) - set(expected))
    per_track, divergent = {}, []
    for track in TRACKS:
        keys = [key for key in expected if key[1] == track]
        max_abs, mism = 0.0, 0
        for key in keys:
            if key not in got:
                continue
            e_side, e_abs, e_x = expected[key]
            g_side, g_abs, g_x = got[key]
            if e_side != g_side or e_abs != g_abs:
                mism += 1
                divergent.append({"k": key[0], "track": track,
                                  "expected_side": e_side, "got_side": g_side,
                                  "expected_abstain": e_abs,
                                  "got_abstain": g_abs})
                continue
            if e_x is None:
                continue
            for i, (e, g) in enumerate(zip(e_x, g_x)):
                diff = abs(e - g)
                max_abs = max(max_abs, diff)
                exact = i in EXACT_INDICES[track]
                if (exact and e != g) or (not exact and diff > tol_abs
                        and diff > tol_rel * max(abs(e), abs(g))):
                    mism += 1
                    divergent.append({"k": key[0], "track": track,
                                      "feature_index": i, "expected": e,
                                      "got": g, "abs_diff": diff,
                                      "exact_required": exact})
        per_track[track] = {"expected": len(keys), "max_abs_diff": max_abs,
                            "mismatches": mism}
    ok = not missing and (allow_extra or not extra) and not divergent
    return {"version": VERSION, "ok": ok, "tol_abs": tol_abs,
            "tol_rel": tol_rel, "per_track": per_track,
            "allow_extra": allow_extra,
            "missing": [list(m) for m in missing],
            "extra": [list(m) for m in extra],
            "divergent": divergent[:50],
            "divergent_total": len(divergent)}


def _row(epoch, flags, last, qty):
    return {"time": epoch, "bid": last - .5, "ask": last + .5, "last": last,
            "volume": int(qty), "time_msc": epoch * 1000, "flags": flags,
            "volume_real": float(qty)}


def self_test():
    base = int(datetime(2026, 12, 15, 10, 15, tzinfo=timezone.utc).timestamp())
    mini, full = [], []
    for j in range(12):                      # 12 bins, aquecimento parcial
        t = base + j * 10
        mini += [_row(t + 1, 1024 + 56, 5640.0 + j * .5, 300),
                 _row(t + 2, 1024 + 88, 5640.5 + j * .5, 100),
                 _row(t + 3, 1024 + 120, 5640.5 + j * .5, 50)]
        if j != 5:                           # bin 5 sem cheio: missing_full
            full.append(_row(t + 1, 1024 + 56, 5640.0 + j * .5, 150))
    exp, endpoints, quality = expected_vectors(
        mini, full, asset="WDO", mini_symbol="WDOF27", full_symbol="DOLF27",
        shift_seconds=0, hypothesis="fixture_rotulo_bruto",
        session_date="2026-12-15")
    assert quality["candidates"] == 12
    assert exp[(36950, "paired_original")][1] == ABSTAIN["missing_full"]
    assert len(exp[(36900, "observable")][2]) == 21
    assert [len(exp[(36900, t)][2]) for t in TRACKS[1:]] == [4, 7, 14, 27]
    # CSV MQL5 simulado = esperado (fixture; execucao real e do Galego)
    lines = []
    for (k, track), (side, abstain, x) in sorted(exp.items()):
        lines.append(",".join([str(k), track, str(side), str(abstain)]
                              + ["%.17g" % v for v in (x or [])]))
    got = parse_mql5_csv("\n".join(lines))
    rep = compare(exp, got)
    assert rep["ok"] and rep["divergent_total"] == 0, rep
    # Divergencia oposta/feature e cobertura reprovam
    bad = dict(got)
    side, abstain, x = bad[(36900, "observable")]
    bad[(36900, "observable")] = (side, abstain, [x[0] + 1e-6] + x[1:])
    assert not compare(exp, bad)["ok"]
    bad2 = dict(got)
    side, abstain, x = bad2[(36900, "mini_original")]
    bad2[(36900, "mini_original")] = (side, abstain,
                                      x[:3] + [x[3] + 1e-13])
    assert not compare(exp, bad2)["ok"]      # discreta: exata
    del bad[(36900, "observable")]
    assert not compare(exp, bad)["ok"]       # faltante
    for bad_text in ("", "36900,observable,0,0,nan",
                     "36900,observable,0,0,1,2"):
        try:
            parse_mql5_csv(bad_text)
            raise AssertionError("CSV invalido aceito: %r" % bad_text)
        except ValueError:
            pass
    # Grade completa: extras reportados, faltante ainda reprova
    grid = dict(got); grid[(33300, "observable")] = (0, 2, None)
    assert compare(exp, grid, allow_extra=True)["ok"]
    assert not compare(exp, grid)["ok"]
    del grid[(36900, "observable")]
    assert not compare(exp, grid, allow_extra=True)["ok"]
    print("qf_mt5_mql5_feature_parity self-test 11/11 OK")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--mini-json")
    ap.add_argument("--full-json")
    ap.add_argument("--mql5-csv")
    ap.add_argument("--asset", default="WDO")
    ap.add_argument("--mini-symbol", default="WDOF27")
    ap.add_argument("--full-symbol", default="DOLF27")
    ap.add_argument("--shift-seconds", type=int, required=False)
    ap.add_argument("--hypothesis")
    ap.add_argument("--session-date")
    ap.add_argument("--tol-abs", type=float, default=1e-12)
    ap.add_argument("--tol-rel", type=float, default=1e-12)
    ap.add_argument("--mql5-all-bins", action="store_true",
                    help="CSV e a grade completa do leitor MQL5")
    ap.add_argument("--output")
    args = ap.parse_args(argv)
    if args.self_test:
        return self_test()
    if not (args.mini_json and args.full_json and args.mql5_csv
            and args.shift_seconds is not None and args.hypothesis
            and args.session_date):
        ap.error("mini/full/mql5-csv/shift/hypothesis/session-date obrigatorios")
    with open(args.mini_json) as f:
        mini = json.load(f)
    with open(args.full_json) as f:
        full = json.load(f)
    with open(args.mql5_csv) as f:
        got = parse_mql5_csv(f.read())
    exp, endpoints, quality = expected_vectors(
        mini, full, asset=args.asset, mini_symbol=args.mini_symbol,
        full_symbol=args.full_symbol, shift_seconds=args.shift_seconds,
        hypothesis=args.hypothesis, session_date=args.session_date)
    report = compare(exp, got, tol_abs=args.tol_abs, tol_rel=args.tol_rel,
                     allow_extra=args.mql5_all_bins)
    report["quality"] = quality
    report["endpoints_missing"] = sum(
        1 for v in endpoints.values() if not v["sided_endpoint"])
    text = json.dumps(report, indent=2)
    if args.output:
        with open(args.output, "w") as f:
            f.write(text + "\n")
    print(text)
    return 0 if report["ok"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
