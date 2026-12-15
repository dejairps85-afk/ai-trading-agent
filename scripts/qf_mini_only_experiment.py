#!/usr/bin/env python3
"""Experimento mini-only causal (Chat 7753327280) -- trilha separada.

Pergunta: decidir so com o mini (sem esperar negocios/watermark do
cheio) ganha cobertura temporal sem perder qualidade preditiva vs o
pareado? Criterios FIXADOS ANTES da avaliacao (CRITERIA abaixo);
nenhuma selecao sobre pregoes futuros, 14-15/12 vistos excluidos,
sem forcar entradas, sem promocao, nenhuma ordem.

Entrada: ticks MT5 mini/cheio (JSON lista de dicts copy_ticks_*:
time,time_msc,bid,ask,last,volume,volume_real,flags) por sessao,
com shift rotulado. Bins de 10s [09:15,14:00) segundo de sessao.
Candidato mini: |buy-sell|*5>=buy+sell (bits do provedor, hipotese
nao validada; ambigui/sem lado fora). Prontidao (Chat 7753492485): mesma janela [09:15,14:00) e mesmo
universo de bins candidatos do mini. Emissao observavel = primeiro
tick da perna em segundo >= k+10; elegivel p/ entrada original
VWAP k+11 somente se emissao == k+10 (nunca usar VWAP de segundo
anterior/simultaneo a emissao tardia como resultado operacional).
Head-to-head mini vs pareado SOMENTE nos bins comuns elegiveis nas
duas pernas; cobertura adicional mini-only (pareado tardio/ausente)
reportada separada. Atrasos sao segundos de sessao/relogio virtual
de replay, NAO latencia real. Pareado exige tambem bin do cheio.
Se validacao minima nao couber (treino 3 + embargo 1 + validacao
>=3 sessoes = >=7), fit BLOQUEADO: publica so cobertura/atraso;
bootstrap MT5 segue exigindo 10 sessoes, sem reduzir.

Features mini (persistencia/delta/volatilidade, so bins <= k):
imbalance, imbalance k-10/k-20, persistencia (fracao dos ultimos 6
bins com mesmo sinal), delta de volume vs media 6 bins, volatilidade
realizada (desvio dos retornos de VWAP por segundo no bin), range,
contagem, lote grande share, spread medio. Pareado acrescenta
imbalance do cheio e divergencia mini-cheio.

Avaliacao: walk-forward cronologico, embargo 1 sessao, RF original
se sklearn disponivel senao baseline constante; horizontes
10/30/60/120/300s rotulo proprio (VWAP mini k+11 -> k+11+h);
skill Brier vs constante, liquido markout sem sobreposicao, 2 ticks
totais principal, WDO R$2,40/WIN R$1,00. Challenger exploratorio so
se CRITERIA passar; bootstrap MT5 segue exigindo 10 sessoes.
"""
import argparse, hashlib, json, math, os, sys
from collections import defaultdict

VERSION = "qf-mini-only-experiment-v2"
START, END = 9 * 3600 + 15 * 60, 14 * 3600
HORIZONS = (10, 30, 60, 120, 300)
SEEN = {"2026-12-14", "2026-12-15"}
CRITERIA = {"min_events": 30, "min_sessions": 3,
            "min_coverage_gain_frac": 0.05,
            "max_median_delay_s_paired_minus_mini": None,
            "skill_must_be_positive": True,
            "net_mean_2ticks_must_be_positive": True,
            "note": "fixados antes da avaliacao; sem baixar p/ obter "
                    "resultado; 14-15/12 excluidos de selecao"}
FEATURES_MINI = ["imbalance", "imbalance_lag10", "imbalance_lag20",
                 "persistence6", "volume_delta6", "realized_vol",
                 "range_ticks", "trade_count_log", "large_share",
                 "spread_mean"]
FEATURES_PAIRED = FEATURES_MINI + ["full_imbalance",
                                   "mini_full_divergence"]


def _side(flags):
    buy, sell = bool(flags & 32), bool(flags & 64)
    if buy == sell:
        return 0
    return 1 if buy else -1


def _bins(ticks, shift, session_date, large_min):
    """Bins 10s + VWAP/segundo + watermark (ultimo segundo visto)."""
    bins, sec_vwap, watermark = {}, {}, None
    for t in ticks:
        sec = int(t["time"]) + shift
        day = sec // 86400
        sod = sec % 86400
        # sessao declarada pelo chamador; so janela importa aqui
        if not (START <= sod < END + 400):
            continue
        watermark = sod if watermark is None else max(watermark, sod)
        if not (START <= sod < END):
            continue
        k = sod - sod % 10
        qty = float(t["volume_real"])
        last = float(t["last"])
        if qty <= 0 or last <= 0 or qty != int(qty):
            continue
        b = bins.setdefault(k, {"buy": 0, "sell": 0, "large": 0,
                                "n": 0, "pv": 0.0, "vol": 0.0,
                                "hi": last, "lo": last,
                                "spread": 0.0, "spread_n": 0,
                                "sec_pv": defaultdict(float),
                                "sec_vol": defaultdict(float)})
        s = _side(int(t["flags"]))
        if s > 0:
            b["buy"] += int(qty)
        elif s < 0:
            b["sell"] += int(qty)
        if qty >= large_min:
            b["large"] += int(qty)
        b["n"] += 1
        b["pv"] += last * qty
        b["vol"] += qty
        b["hi"] = max(b["hi"], last)
        b["lo"] = min(b["lo"], last)
        bid, ask = float(t["bid"]), float(t["ask"])
        if 0 < bid < ask:
            b["spread"] += ask - bid
            b["spread_n"] += 1
        b["sec_pv"][sod] += last * qty
        b["sec_vol"][sod] += qty
        sv = sec_vwap.setdefault(sod, [0.0, 0.0])
        sv[0] += last * qty
        sv[1] += qty
    vwap = {s: pv / v for s, (pv, v) in sec_vwap.items() if v}
    return bins, vwap, watermark


def _imb(b):
    tot = b["buy"] + b["sell"]
    return (b["buy"] - b["sell"]) / tot if tot else 0.0


def _features(mini, k, tick_size, full=None):
    b = mini[k]
    imbs = [_imb(mini[kk]) if kk in mini else 0.0
            for kk in range(k - 50, k + 1, 10)]
    sign = 1 if imbs[-1] > 0 else -1 if imbs[-1] < 0 else 0
    persistence = (sum(1 for x in imbs if sign and x * sign > 0)
                   / len(imbs)) if sign else 0.0
    vols = [mini[kk]["vol"] if kk in mini else 0.0
            for kk in range(k - 50, k, 10)]
    mean_vol = sum(vols) / len(vols) if vols else 0.0
    vwaps = [b["sec_pv"][s] / b["sec_vol"][s]
             for s in sorted(b["sec_vol"])]
    rets = [math.log(vwaps[i + 1] / vwaps[i])
            for i in range(len(vwaps) - 1) if vwaps[i] > 0]
    rvol = (math.sqrt(sum(r * r for r in rets)) if rets else 0.0)
    feats = [_imb(b),
             _imb(mini[k - 10]) if k - 10 in mini else 0.0,
             _imb(mini[k - 20]) if k - 20 in mini else 0.0,
             persistence,
             (b["vol"] - mean_vol) / mean_vol if mean_vol else 0.0,
             rvol, (b["hi"] - b["lo"]) / tick_size,
             math.log1p(b["n"]),
             b["large"] / b["vol"] if b["vol"] else 0.0,
             b["spread"] / b["spread_n"] if b["spread_n"] else 0.0]
    if full is not None:
        fb = full.get(k)
        fimb = _imb(fb) if fb else 0.0
        feats += [fimb, _imb(b) - fimb]
    return feats


def _emission_sod(ticks, shift, k):
    """Primeiro segundo de sessao >=k+10 com tick, dentro da janela;
    None se nenhum ate END. Relogio virtual/sessao, nao latencia."""
    secs = sorted({(int(t["time"]) + shift) % 86400 for t in ticks
                   if START <= (int(t["time"]) + shift) % 86400 < END})
    later = [x for x in secs if x >= k + 10]
    return later[0] if later else None


def build_events(sessions, tick_size=0.5, large_mini=250,
                 large_full=100):
    """Mesma janela/universo: candidatos dos bins mini [09:15,14:00).
    mini_eligible/paired_eligible: emissao == k+10 (entrada VWAP
    k+11 posterior a emissao). Tardio/ausente contado, nunca entra
    no resultado operacional com VWAP anterior a emissao."""
    events = []
    for sess in sessions:
        date = sess["session_date"]
        if date in SEEN:
            continue
        shift = int(sess.get("shift_seconds", 0))
        mini, vwap, _ = _bins(sess["mini"], shift, date, large_mini)
        full, _, _ = _bins(sess.get("full") or [], shift, date,
                           large_full)
        for k in sorted(mini):
            b = mini[k]
            tot = b["buy"] + b["sell"]
            if not tot or abs(b["buy"] - b["sell"]) * 5 < tot:
                continue
            if k + 21 >= END:
                continue
            side = 1 if b["buy"] > b["sell"] else -1
            mini_em = _emission_sod(sess["mini"], shift, k)
            full_em = _emission_sod(sess.get("full") or [], shift, k)
            mini_delay = (mini_em - (k + 10)
                          if mini_em is not None else None)
            paired_delay = (full_em - (k + 10)
                            if full_em is not None and k in full
                            else None)
            mini_elig = mini_delay == 0
            paired_elig = paired_delay == 0
            outcomes = {}
            entry = vwap.get(k + 11)
            for h in HORIZONS:
                exit_ = vwap.get(k + 11 + h)
                outcomes[str(h)] = (
                    {"entry": entry, "exit": exit_,
                     "entry_sec": k + 11, "exit_sec": k + 11 + h}
                    if entry and exit_ else None)
            events.append({
                "session_date": date, "k": k, "side": side,
                "window": [START, END],
                "features_mini": _features(mini, k, tick_size),
                "features_paired": _features(mini, k, tick_size,
                                             full),
                "mini_emission_sec": mini_em,
                "paired_emission_sec": (full_em if k in full
                                        else None),
                "mini_delay_s": mini_delay,
                "paired_delay_s": paired_delay,
                "mini_eligible": mini_elig,
                "paired_eligible": paired_elig,
                "paired_available": paired_elig,
                "common_eligible": mini_elig and paired_elig,
                "additional_mini_only": mini_elig and not paired_elig,
                "paired_status": ("eligible" if paired_elig else
                                  "late" if paired_delay is not None
                                  else "missing_full_bin_or_tick"),
                "mini_status": ("eligible" if mini_elig else
                                "late" if mini_delay is not None
                                else "missing_tick"),
                "clock_semantics": "session_second_virtual_replay_"
                                   "not_real_latency",
                "outcomes": outcomes})
    return events


def _delay_stats(events, key):
    d = sorted(e[key] for e in events if e[key] is not None)
    if not d:
        return {"n": 0, "median_s": None, "p95_s": None,
                "max_s": None}
    return {"n": len(d), "median_s": d[len(d) // 2],
            "p95_s": d[min(len(d) - 1, int(0.95 * len(d)))],
            "max_s": d[-1]}


def readiness(events):
    """Cobertura mesma janela/bins + bloqueio de fit. Seis sessoes
    nao suportam validacao minima (>=7); bootstrap MT5 = 10."""
    dates = sorted({e["session_date"] for e in events})
    mini_e = [e for e in events if e["mini_eligible"]]
    common = [e for e in events if e["common_eligible"]]
    additional = [e for e in events if e["additional_mini_only"]]
    val_possible = max(0, len(dates) - 4)  # 3 treino + 1 embargo
    reasons = []
    if val_possible < CRITERIA["min_sessions"]:
        reasons.append("insufficient_validation_sessions")
    if len(dates) < 10:
        reasons.append("bootstrap_mt5_requires_10_sessions")
    per_session = {}
    for d in dates:
        ev = [e for e in events if e["session_date"] == d]
        per_session[d] = {
            "candidate_bins": len(ev),
            "mini_eligible": sum(e["mini_eligible"] for e in ev),
            "common_eligible": sum(e["common_eligible"]
                                   for e in ev),
            "additional_mini_only": sum(
                e["additional_mini_only"] for e in ev),
            "paired_late": sum(e["paired_status"] == "late"
                               for e in ev),
            "paired_missing": sum(
                e["paired_status"] == "missing_full_bin_or_tick"
                for e in ev)}
    return {
        "window_session_sec": [START, END],
        "same_window_same_candidate_bins": True,
        "clock_semantics": "session_second_virtual_replay_"
                           "not_real_latency",
        "entry_rule": "eligible_only_emission_eq_k_plus_10_"
                      "entry_vwap_k_plus_11_after_emission",
        "sessions": dates, "candidate_bins": len(events),
        "mini_eligible": len(mini_e),
        "mini_late": sum(e["mini_status"] == "late" for e in events),
        "mini_missing": sum(e["mini_status"] == "missing_tick"
                            for e in events),
        "common_eligible_bins": len(common),
        "additional_mini_only_bins": len(additional),
        "additional_frac_of_mini_eligible": (
            len(additional) / len(mini_e) if mini_e else None),
        "coverage_gain_vs_paired_frac": (
            len(additional) / len(common) if common else None),
        "paired_late": sum(e["paired_status"] == "late"
                           for e in events),
        "paired_missing": sum(
            e["paired_status"] == "missing_full_bin_or_tick"
            for e in events),
        "mini_delay_virtual_s": _delay_stats(events, "mini_delay_s"),
        "paired_delay_virtual_s": _delay_stats(
            events, "paired_delay_s"),
        "per_session": per_session,
        "validation_sessions_possible": val_possible,
        "min_sessions_for_fit": 7,
        "bootstrap_mt5_min_sessions": 10,
        "fit_blocked": val_possible < CRITERIA["min_sessions"],
        "fit_block_reasons": reasons,
        "full_is_reference_not_replaced": True}


def _brier(pairs):
    return (sum((p - y) ** 2 for p, y in pairs) / len(pairs)
            if pairs else None)


def evaluate(events, asset="WDO"):
    """Walk-forward expansivo (min 3 treino + 1 embargo), RF se
    sklearn, senao constante. Sem selecao em sessao vista."""
    fee = 2.40 if asset == "WDO" else 1.00
    tick_value = 10.0 if asset == "WDO" else 0.20
    tick_size = 0.5 if asset == "WDO" else 5.0
    dates = sorted({e["session_date"] for e in events})
    try:
        from sklearn.ensemble import RandomForestClassifier
        have_sk = True
    except Exception:
        have_sk = False
    ready = readiness(events)
    report = {"version": VERSION, "asset": asset,
              "criteria_preregistered": CRITERIA,
              "sessions": dates, "events": len(events),
              "readiness": ready,
              "paired_available": ready["common_eligible_bins"],
              "coverage_gain_frac":
                  ready["additional_frac_of_mini_eligible"],
              "paired_delay_s_median":
                  ready["paired_delay_virtual_s"]["median_s"],
              "fit_blocked": ready["fit_blocked"],
              "tracks": {},
              "orders_sent": 0, "promotion_approved": False}
    # Head-to-head: MESMOS bins comuns elegiveis. mini_only_all =
    # elegiveis mini (comuns+adicionais) p/ criterios; adicional
    # separado abaixo, sem atribuir qualidade do comum a ele.
    for track, key in (("mini_only_common", "features_mini"),
                       ("paired_common", "features_paired"),
                       ("mini_only", "features_mini")):
        if track.endswith("_common"):
            pool = [e for e in events if e["common_eligible"]]
        else:
            pool = [e for e in events if e["mini_eligible"]]
        report["tracks"][track] = {}
        for h in HORIZONS:
            pairs, nets, sess_used = [], [], set()
            folds = ([] if ready["fit_blocked"]
                     else range(3, len(dates) - 1))
            for i in folds:
                train = [e for e in pool
                         if e["session_date"] in dates[:i]
                         and e["outcomes"][str(h)]]
                val = [e for e in pool
                       if e["session_date"] == dates[i + 1]
                       and e["outcomes"][str(h)]]
                if len(train) < 30 or not val:
                    continue
                ytr = [1 if (e["outcomes"][str(h)]["exit"]
                             - e["outcomes"][str(h)]["entry"])
                       * e["side"] > 0 else 0 for e in train]
                prev = sum(ytr) / len(ytr)
                if have_sk and len(set(ytr)) > 1:
                    m = RandomForestClassifier(
                        n_estimators=100, max_depth=4,
                        min_samples_leaf=30, random_state=42)
                    m.fit([e[key] for e in train], ytr)
                    ps = [float(p[list(m.classes_).index(1)])
                          if 1 in m.classes_ else prev
                          for p in m.predict_proba(
                              [e[key] for e in val])]
                else:
                    ps = [prev] * len(val)
                last_exit = -1
                for e, p in zip(val, ps):
                    o = e["outcomes"][str(h)]
                    y = 1 if (o["exit"] - o["entry"]) * e["side"] > 0 \
                        else 0
                    pairs.append((p, y, prev))
                    sess_used.add(e["session_date"])
                    if p >= 0.55 and e["k"] + 11 >= last_exit:
                        gross = ((o["exit"] - o["entry"]) * e["side"]
                                 / tick_size * tick_value)
                        nets.append(gross - fee
                                    - 2 * tick_value)
                        last_exit = e["k"] + 11 + h
            skill = None
            if pairs:
                skill = (_brier([(prev, y) for _, y, prev in pairs])
                         - _brier([(p, y) for p, y, _ in pairs]))
            report["tracks"][track][str(h)] = {
                "oos_events": len(pairs),
                "sessions": len(sess_used),
                "brier_skill_vs_constant": skill,
                "selected_events": len(nets),
                "net_mean_2ticks_brl": (sum(nets) / len(nets)
                                        if nets else None),
                "model": ("not_fitted_fit_blocked"
                          if ready["fit_blocked"] else
                          "rf_original" if have_sk
                          else "constant_only"),
                "pool_bins": len(pool),
                "same_bins_as_paired_common":
                    track.endswith("_common")}
    add = [e for e in events if e["additional_mini_only"]]
    report["additional_coverage_separate"] = {
        "bins": len(add),
        "paired_late": sum(e["paired_status"] == "late" for e in add),
        "paired_missing": sum(
            e["paired_status"] == "missing_full_bin_or_tick"
            for e in add),
        "outcome_present_by_horizon": {
            str(h): sum(bool(e["outcomes"][str(h)]) for e in add)
            for h in HORIZONS},
        "note": "cobertura adicional separada; qualidade so no "
                "head-to-head de bins comuns e no mini_only_all "
                "quando fit nao bloqueado"}
    # veredito pelos criterios pre-fixados (mini-only, melhor h)
    verdict = {"challenger": None, "reasons": []}
    gain = report["coverage_gain_frac"] or 0.0
    if ready["fit_blocked"]:
        verdict["reasons"].append(
            "fit_blocked_insufficient_validation_sessions")
    if gain < CRITERIA["min_coverage_gain_frac"]:
        verdict["reasons"].append("coverage_gain_below_preregistered")
    for h in HORIZONS:
        t = report["tracks"]["mini_only"][str(h)]
        if (t["selected_events"] >= CRITERIA["min_events"]
                and t["sessions"] >= CRITERIA["min_sessions"]
                and (t["brier_skill_vs_constant"] or 0) > 0
                and (t["net_mean_2ticks_brl"] or 0) > 0
                and gain >= CRITERIA["min_coverage_gain_frac"]):
            verdict["challenger"] = {
                "track": "mini_only", "horizon_s": h,
                "status": "exploratory_only_not_promoted"}
            break
    if not verdict["challenger"]:
        verdict["reasons"].append(
            "no_horizon_met_preregistered_criteria")
    report["verdict"] = verdict
    return report


def _tick(epoch, flags, last, qty):
    return {"time": epoch, "time_msc": epoch * 1000, "bid": last - 0.5,
            "ask": last + 0.5, "last": last, "volume": qty,
            "volume_real": float(qty), "flags": flags}


def self_test():
    checks = []

    def check(c, n):
        checks.append(n)
        assert c, n

    base = 20000 * 86400  # dia arbitrario; sod via shift
    sessions = []
    for d in range(6):
        mini, full = [], []
        price = 5600.0
        for k in range(START, START + 600, 10):
            up = (k // 10) % 2 == 0
            for s in range(10):
                price += 0.5 if up else -0.5
                mini.append(_tick(base + k + s,
                                  32 if up else 64, price, 300))
            if k % 30 == 0:  # cheio esparso: pareado atrasa/falta
                full.append(_tick(base + k + 25, 32, price, 100))
            if k == START + 20:  # um bin comum elegivel nas 2 pernas
                full.append(_tick(base + k, 32, price, 100))
                full.append(_tick(base + k + 10, 32, price, 100))
        # segundos de saida p/ outcomes
        for s in range(START + 600, START + 1000):
            mini.append(_tick(base + s, 32, price + 1.0, 10))
        sessions.append({"session_date": "2026-12-%02d" % (4 + d),
                         "shift_seconds": 0, "mini": mini,
                         "full": full})
    sessions.append({"session_date": "2026-12-15",
                     "shift_seconds": 0, "mini": sessions[0]["mini"],
                     "full": []})
    events = build_events(sessions)
    check(events and all(e["session_date"] != "2026-12-15"
                         for e in events),
          "mini-only eventos sem sessao vista")
    check(any(e["additional_mini_only"] for e in events)
          and sum(e["mini_eligible"] for e in events) >= 360
          and any(e["common_eligible"] for e in events),
          "mini-only nao espera cheio cobertura adicional")
    ready = readiness(events)
    check(ready["fit_blocked"] and len(ready["sessions"]) == 6
          and ready["validation_sessions_possible"] == 2
          and ready["bootstrap_mt5_min_sessions"] == 10,
          "seis sessoes fit bloqueado bootstrap 10")
    check(ready["common_eligible_bins"]
          + ready["additional_mini_only_bins"]
          == ready["mini_eligible"],
          "comuns mais adicionais igual mini elegivel")
    check(all(len(e["features_mini"]) == len(FEATURES_MINI)
              and len(e["features_paired"]) == len(FEATURES_PAIRED)
              for e in events), "features persistencia delta vol")
    rep = evaluate(events)
    check(rep["coverage_gain_frac"] > 0
          and rep["paired_delay_s_median"] is not None
          and rep["fit_blocked"]
          and rep["tracks"]["mini_only_common"]["10"]["pool_bins"]
          == rep["tracks"]["paired_common"]["10"]["pool_bins"]
          == rep["readiness"]["common_eligible_bins"]
          and rep["tracks"]["mini_only"]["10"]["model"]
          == "not_fitted_fit_blocked"
          and rep["verdict"]["challenger"] is None
          and rep["orders_sent"] == 0
          and rep["promotion_approved"] is False,
          "mesmos bins comuns fit bloqueado sem promocao")
    # tardio: emissao depois de k+10 nao usa VWAP k+11 operacional
    late_sess = [{"session_date": "2026-12-04", "shift_seconds": 0,
                  "mini": [_tick(base + START + s, 32, 5600.0, 300)
                           for s in range(10)]
                  + [_tick(base + START + 15, 32, 5601.0, 10),
                     _tick(base + START + 21, 32, 5601.0, 10)],
                  "full": [_tick(base + START + 5, 32, 5600.0, 100),
                           _tick(base + START + 12, 32, 5600.0, 100)]}]
    late = build_events(late_sess)
    check(late and not late[0]["mini_eligible"]
          and late[0]["mini_status"] == "late"
          and not late[0]["common_eligible"]
          and not late[0]["additional_mini_only"],
          "emissao tardia inelegivel sem VWAP anterior")
    check(rep["criteria_preregistered"] is CRITERIA,
          "criterios pre-fixados")
    print("qf_mini_only_experiment self-test %d/%d OK"
          % (len(checks), len(checks)))
    for n in checks:
        print(" -", n)
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--sessions-json",
                    help="lista [{session_date,shift_seconds,"
                         "mini,full}]")
    ap.add_argument("--asset", default="WDO")
    ap.add_argument("--out")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    if not a.sessions_json:
        ap.error("--sessions-json obrigatorio")
    sessions = json.load(open(a.sessions_json, "rb"))
    events = build_events(
        sessions, tick_size=0.5 if a.asset == "WDO" else 5.0)
    report = evaluate(events, a.asset)
    text = json.dumps(report, indent=1, sort_keys=True)
    if a.out:
        open(a.out, "wb").write(text.encode("utf-8"))
    print(text[:4000])
    return 0


if __name__ == "__main__":
    sys.exit(main())
