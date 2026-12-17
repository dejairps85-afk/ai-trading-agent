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

Emissao incremental (Chat 7749973265): QF_EmitAllVectors pos-ingestao
NAO comprova disponibilidade temporal. O leitor MQL5 incremental
emite cada bin somente apos o fechamento observado nas DUAS pernas
(watermarks mini/cheio >= k+10), com relogio virtual rotulado:
k,track,side,abstain,virtual_clock_sec,watermark_mini_sec,
watermark_full_sec,incremental_after_bin_close_virtual_clock,f0,...
Este comparador valida os metadados (fechamento, watermarks <=
relogio virtual, ordem monotona de k/relogio), reporta atraso vs
decisao k+11, simula o plano de emissao a partir dos ticks
(--incremental-plan) e verifica causalidade por prefixos
(ticks < k+10) e tick futuro extremo em k+11 (--prefix-sample /
--prefix-ks): feature de k nao pode mudar com o futuro.
"""
import argparse, csv, json, math
from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo
SESSION_TZ = ZoneInfo("America/Sao_Paulo")

from profit_rf_pilot import START, END
from qf_mt5_data_profile import build_bins, candidates, feature_vectors
from qf_mt5_observable_features import (FEATURE_NAMES, TICK, _features,
                                        build_observable_bins)

VERSION = "qf-mt5-mql5-feature-parity-v5"
INCREMENTAL_LABEL = "incremental_after_bin_close_virtual_clock"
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


def parse_mql5_csv_meta(text):
    """CSV MQL5 -> (rows, meta, ordem). Meta incremental opcional:
    colunas 4..7 = virtual_clock_sec,watermark_mini_sec,
    watermark_full_sec,rotulo. Valida fechamento do bin nas duas
    pernas (watermarks >= k+10), watermarks <= relogio virtual e
    ordem monotona (k nao decresce; relogio virtual nao decresce).
    Linha sem meta e aceita (grade pos-ingestao), mas nao comprova
    disponibilidade temporal: ver --require-incremental."""
    rows, meta, order = {}, {}, []
    last_k, last_virtual = None, None
    for rec in csv.reader(text.strip().splitlines()):
        if not rec or rec[0].startswith("#"):
            continue
        if len(rec) < 4:
            raise ValueError("linha CSV curta: %r" % rec)
        k, track, side, abstain = int(rec[0]), rec[1], int(rec[2]), int(rec[3])
        if track not in ARM_LEN:
            raise ValueError("track desconhecida: %s" % track)
        rest = rec[4:]
        if len(rest) >= 4 and rest[3] == INCREMENTAL_LABEL:
            virtual, wm_mini, wm_full = (int(rest[0]), int(rest[1]),
                                         int(rest[2]))
            if wm_mini < k + 10 or wm_full < k + 10:
                raise ValueError(
                    "emissao antes do fechamento k=%d %s wm=%d/%d"
                    % (k, track, wm_mini, wm_full))
            if virtual < k + 10 or wm_mini > virtual or wm_full > virtual:
                raise ValueError(
                    "relogio virtual incoerente k=%d %s virtual=%d wm=%d/%d"
                    % (k, track, virtual, wm_mini, wm_full))
            if last_virtual is not None and virtual < last_virtual:
                raise ValueError("relogio virtual regressivo k=%d" % k)
            last_virtual = virtual
            meta[(k, track)] = {"virtual_clock_sec": virtual,
                                "watermark_mini_sec": wm_mini,
                                "watermark_full_sec": wm_full,
                                "emission_mode": INCREMENTAL_LABEL,
                                "delay_after_close_sec": virtual - (k + 10),
                                "late_for_decision_k_plus_11": virtual >= k + 11}
            rest = rest[4:]
        if last_k is not None and k < last_k:
            raise ValueError("ordem de bins regressiva k=%d" % k)
        last_k = k
        feats = [float(v) for v in rest]
        if abstain == ABSTAIN["ok"] and len(feats) != ARM_LEN[track]:
            raise ValueError("comprimento %s k=%d: %d != %d"
                             % (track, k, len(feats), ARM_LEN[track]))
        if any(not math.isfinite(v) for v in feats):
            raise ValueError("feature nao finita k=%d %s" % (k, track))
        if (k, track) in rows:
            raise ValueError("duplicata k=%d %s" % (k, track))
        rows[(k, track)] = (side, abstain, feats or None)
        order.append((k, track))
    if not rows:
        raise ValueError("lote MQL5 vazio")
    return rows, meta, order


def parse_mql5_csv(text):
    return parse_mql5_csv_meta(text)[0]


def compare(expected, got, *, tol_abs=1e-12, tol_rel=1e-12,
            allow_extra=False, meta=None, pending_from_k=None):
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
    # Bins pendentes da emissao incremental (sem fechamento nas duas
    # pernas) sao cobertura explicada, nao divergencia.
    missing_pending = [m for m in missing
                       if pending_from_k is not None and m[0] >= pending_from_k]
    missing_real = [m for m in missing if m not in missing_pending]
    ok = not missing_real and (allow_extra or not extra) and not divergent
    report = {"version": VERSION, "ok": ok, "tol_abs": tol_abs,
              "tol_rel": tol_rel, "per_track": per_track,
              "allow_extra": allow_extra,
              "missing": [list(m) for m in missing_real],
              "missing_pending_incremental": [list(m)
                                              for m in missing_pending],
              "extra": [list(m) for m in extra],
              "divergent": divergent[:50],
              "divergent_total": len(divergent)}
    if meta is not None:
        # Disponibilidade temporal: so linhas com meta incremental
        # comprovam emissao apos fechamento; atraso medido no relogio
        # virtual (segundo de sessao), nao latencia real de relogio.
        delays = [m["delay_after_close_sec"] for m in meta.values()]
        report["incremental"] = {
            "emission_mode": INCREMENTAL_LABEL,
            "rows_with_meta": len(meta), "rows_total": len(got),
            "bins_with_meta": len({k for k, _ in meta}),
            "all_rows_incremental": len(meta) == len(got),
            "max_delay_after_close_sec": max(delays) if delays else None,
            "late_for_decision_k_plus_11_rows": sum(
                1 for m in meta.values()
                if m["late_for_decision_k_plus_11"]),
            "virtual_clock_is_labelled_replay_not_wall_clock": True}
    return report


def _session_sec(row, shift_seconds, session_date):
    dt = datetime.fromtimestamp(row["time"] + shift_seconds,
                                tz=timezone.utc).astimezone(SESSION_TZ)
    if dt.date().isoformat() != session_date:
        return None
    return dt.hour * 3600 + dt.minute * 60 + dt.second


def incremental_plan(mini_rows, full_rows, *, shift_seconds, session_date,
                     from_k=START):
    """Simula a emissao incremental do leitor MQL5 a partir dos ticks:
    intercalacao causal do serializador (time_msc,time,mini<full,
    indice original); bin k emitido somente quando os watermarks das
    DUAS pernas >= k+10; relogio virtual = segundo de sessao do tick
    gatilho. Sem flush no fim: bins sem fechamento observado nas duas
    pernas ficam pendentes (cobertura explicada, nao fabricada)."""
    merged = []
    for role_i, rows in enumerate((mini_rows, full_rows)):
        for i, r in enumerate(rows):
            merged.append(((r["time_msc"], r["time"], role_i, i),
                           role_i, r))
    merged.sort(key=lambda t: t[0])
    if from_k < START or from_k >= END or from_k % 10:
        raise ValueError("from_k fora da grade/janela")
    watermarks = [-1, -1]
    next_k, plan, late = from_k, [], 0
    for _, role_i, r in merged:
        sec = _session_sec(r, shift_seconds, session_date)
        if sec is None:
            continue
        if START <= sec < next_k:
            late += 1            # mutaria bin ja emitido: reprova
            continue
        if sec > watermarks[role_i]:
            watermarks[role_i] = sec
        while (next_k + 21 < END and watermarks[0] >= next_k + 10
               and watermarks[1] >= next_k + 10):
            plan.append({"k": next_k, "virtual_clock_sec": sec,
                         "watermark_mini_sec": watermarks[0],
                         "watermark_full_sec": watermarks[1],
                         "trigger_role": "mini" if role_i == 0 else "full",
                         "trigger_time_msc": r["time_msc"],
                         "delay_after_close_sec": sec - (next_k + 10),
                         "late_for_decision_k_plus_11": sec >= next_k + 11})
            next_k += 10
    pending = list(range(next_k, END - 21, 10))
    return {"emission_mode": INCREMENTAL_LABEL, "from_k": from_k,
            "emitted_bins": len(plan), "plan": plan,
            "pending_count": len(pending),
            "pending_first_k": pending[0] if pending else None,
            "pending_last_k": pending[-1] if pending else None,
            "pending_reason": ("sem fechamento observado nas duas pernas "
                               "(watermark mini/cheio < k+10); sem flush "
                               "pos-ingestao"),
            "late_after_emission": late,
            "watermark_mini_sec": watermarks[0],
            "watermark_full_sec": watermarks[1],
            "max_delay_after_close_sec": max(
                (p["delay_after_close_sec"] for p in plan), default=None),
            "late_for_decision_k_plus_11_bins": sum(
                1 for p in plan if p["late_for_decision_k_plus_11"])}


def _at_k(expected, k):
    return {t: expected.get((k, t), (0, ABSTAIN["no_mini_bin"], None))
            for t in TRACKS}


def prefix_causality(mini_rows, full_rows, *, asset, mini_symbol,
                     full_symbol, shift_seconds, hypothesis, session_date,
                     ks):
    """Causalidade por prefixos + tick futuro extremo (Chat
    7749973265): para cada k, o vetor de k calculado (a) so com ticks
    de segundo de sessao < k+10 (prefixo ate o fechamento do bin) e
    (b) com tick futuro extremo em k+11 nas duas pernas (preco/qtd
    absurdos) deve ser EXATAMENTE igual ao calculado com todos os
    ticks. Divergencia = vazamento de futuro."""
    kw = dict(asset=asset, mini_symbol=mini_symbol,
              full_symbol=full_symbol, shift_seconds=shift_seconds,
              hypothesis=hypothesis, session_date=session_date)
    full_exp, _, _ = expected_vectors(mini_rows, full_rows, **kw)
    sess = date.fromisoformat(session_date)
    midnight = int(datetime(sess.year, sess.month, sess.day,
                            tzinfo=SESSION_TZ).timestamp())
    divergent = []
    for k in ks:
        want = _at_k(full_exp, k)
        prefix = {role: [r for r in rows
                         if (_session_sec(r, shift_seconds, session_date)
                             is not None
                             and _session_sec(r, shift_seconds,
                                              session_date) < k + 10)]
                  for role, rows in (("mini", mini_rows),
                                     ("full", full_rows))}
        got_prefix = _at_k(expected_vectors(prefix["mini"],
                                            prefix["full"], **kw)[0], k)
        epoch = midnight - shift_seconds + k + 11   # segundo k+11
        extreme_mini = list(mini_rows) + [_row(epoch, 1024 + 56,
                                               1000000.0, 1000000)]
        extreme_full = list(full_rows) + [_row(epoch, 1024 + 88,
                                               1000000.0, 1000000)]
        got_extreme = _at_k(expected_vectors(extreme_mini,
                                             extreme_full, **kw)[0], k)
        for track in TRACKS:
            if got_prefix[track] != want[track]:
                divergent.append({"k": k, "track": track,
                                  "check": "prefix_lt_k_plus_10"})
            if got_extreme[track] != want[track]:
                divergent.append({"k": k, "track": track,
                                  "check": "extreme_future_tick_k_plus_11"})
    return {"ks_checked": list(ks), "tracks_per_k": len(TRACKS),
            "checks": ["prefix_lt_k_plus_10",
                       "extreme_future_tick_k_plus_11"],
            "divergent": divergent, "ok": not divergent}


def _row(epoch, flags, last, qty):
    return {"time": epoch, "bid": last - .5, "ask": last + .5, "last": last,
            "volume": int(qty), "time_msc": epoch * 1000, "flags": flags,
            "volume_real": float(qty)}


def self_test():
    base = int(datetime(2026, 12, 15, 13, 15, tzinfo=timezone.utc).timestamp())  # 10:15 BRT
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
    # Emissao incremental: meta apos fechamento nas duas pernas
    plan = incremental_plan(mini, full, shift_seconds=0,
                            session_date="2026-12-15", from_k=36900)
    assert plan["emitted_bins"] == 11 and plan["pending_first_k"] == 37010
    assert plan["late_after_emission"] == 0
    assert all(p["watermark_mini_sec"] >= p["k"] + 10
               and p["watermark_full_sec"] >= p["k"] + 10
               for p in plan["plan"])
    by_k = {p["k"]: p for p in plan["plan"]}
    inc_lines = []
    for (k, track), (side, abstain, x) in sorted(exp.items()):
        if k not in by_k:
            continue                 # pendente: sem flush pos-ingestao
        p = by_k[k]
        inc_lines.append(",".join(
            [str(k), track, str(side), str(abstain),
             str(p["virtual_clock_sec"]), str(p["watermark_mini_sec"]),
             str(p["watermark_full_sec"]), INCREMENTAL_LABEL]
            + ["%.17g" % v for v in (x or [])]))
    inc_rows, inc_meta, _ = parse_mql5_csv_meta("\n".join(inc_lines))
    inc_exp = {key: v for key, v in exp.items() if key[0] in by_k}
    inc_rep = compare(inc_exp, inc_rows, meta=inc_meta)
    assert inc_rep["ok"] and inc_rep["incremental"]["all_rows_incremental"]
    assert inc_rep["incremental"]["bins_with_meta"] == 11
    # Meta antes do fechamento / relogio incoerente reprovam
    for bad_meta in (
            "36900,observable,0,2,36909,36909,36910," + INCREMENTAL_LABEL,
            "36900,observable,0,2,36910,36911,36910," + INCREMENTAL_LABEL,
            "36910,observable,0,2,36920,36920,36920," + INCREMENTAL_LABEL
            + "\n36900,observable,0,2,36910,36910,36910,"
            + INCREMENTAL_LABEL):
        try:
            parse_mql5_csv_meta(bad_meta)
            raise AssertionError("meta invalida aceita: %r" % bad_meta)
        except ValueError:
            pass
    # Causalidade: prefixos < k+10 e tick futuro extremo em k+11
    causal = prefix_causality(
        mini, full, asset="WDO", mini_symbol="WDOF27",
        full_symbol="DOLF27", shift_seconds=0,
        hypothesis="fixture_rotulo_bruto", session_date="2026-12-15",
        ks=sorted({k for k, _ in exp}))
    assert causal["ok"] and not causal["divergent"], causal
    pend_rep = compare(exp, inc_rows, meta=inc_meta,
                       pending_from_k=plan["pending_first_k"])
    assert pend_rep["ok"] and len(
        pend_rep["missing_pending_incremental"]) == 5
    print("qf_mt5_mql5_feature_parity self-test 18/18 OK")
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
    ap.add_argument("--require-incremental", action="store_true",
                    help="todas as linhas com meta incremental "
                         "(emissao apos fechamento, relogio virtual)")
    ap.add_argument("--from-k", type=int, default=START,
                    help="primeiro bin da emissao incremental")
    ap.add_argument("--allow-pending", action="store_true",
                    help="bins sem fechamento nas duas pernas contam "
                         "como cobertura pendente, nao divergencia")
    ap.add_argument("--incremental-plan", action="store_true",
                    help="inclui plano de emissao incremental simulado "
                         "dos ticks (bins emitidos/pendentes)")
    ap.add_argument("--prefix-sample", type=int, default=0,
                    help="causalidade por prefixos/tick futuro extremo "
                         "em N bins igualmente espacados")
    ap.add_argument("--prefix-ks",
                    help="causalidade nos bins k listados (virgula)")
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
        got, meta, _order = parse_mql5_csv_meta(f.read())
    exp, endpoints, quality = expected_vectors(
        mini, full, asset=args.asset, mini_symbol=args.mini_symbol,
        full_symbol=args.full_symbol, shift_seconds=args.shift_seconds,
        hypothesis=args.hypothesis, session_date=args.session_date)
    plan = None
    if args.incremental_plan or args.allow_pending:
        plan = incremental_plan(mini, full,
                                shift_seconds=args.shift_seconds,
                                session_date=args.session_date,
                                from_k=args.from_k)
    report = compare(exp, got, tol_abs=args.tol_abs, tol_rel=args.tol_rel,
                     allow_extra=args.mql5_all_bins, meta=meta,
                     pending_from_k=(plan["pending_first_k"]
                                     if args.allow_pending and plan
                                     else None))
    if args.require_incremental and len(meta) != len(got):
        report["ok"] = False
        report["require_incremental_failed"] = {
            "rows_with_meta": len(meta), "rows_total": len(got)}
    if args.incremental_plan and plan is not None:
        summary = dict(plan); summary.pop("plan", None)
        report["incremental_plan"] = summary
        if plan["late_after_emission"]:
            report["ok"] = False
    ks = []
    if args.prefix_ks:
        ks = [int(v) for v in args.prefix_ks.split(",") if v.strip()]
    elif args.prefix_sample > 0:
        all_ks = sorted({k for k, _ in exp})
        step = max(1, len(all_ks) // args.prefix_sample)
        ks = all_ks[::step][:args.prefix_sample]
    if ks:
        report["prefix_causality"] = prefix_causality(
            mini, full, asset=args.asset, mini_symbol=args.mini_symbol,
            full_symbol=args.full_symbol,
            shift_seconds=args.shift_seconds,
            hypothesis=args.hypothesis, session_date=args.session_date,
            ks=ks)
        if not report["prefix_causality"]["ok"]:
            report["ok"] = False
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
