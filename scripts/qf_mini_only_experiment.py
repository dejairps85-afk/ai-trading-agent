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
nao validada; ambigui/sem lado fora). Mini-only emite no fechamento
do bin mini (watermark mini >= k+10); pareado exige tambem bin do
cheio presente e watermark cheio >= k+10 -- atraso de emissao
medido em segundos de sessao (cobertura temporal).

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

VERSION = "qf-mini-only-experiment-v1"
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


def build_events(sessions, tick_size=0.5, large_mini=250,
                 large_full=100):
    """sessions: [{session_date, shift_seconds, mini:[ticks],
    full:[ticks]}]. Retorna eventos mini/paired com atraso de
    emissao (segundo de sessao em que o fechamento e observavel:
    mini k+10; pareado max(k+10, primeiro segundo >=k+10 com tick
    do cheio) -- sem tick do cheio, pareado nao emite)."""
    events = []
    for sess in sessions:
        date = sess["session_date"]
        if date in SEEN:
            continue
        shift = int(sess.get("shift_seconds", 0))
        mini, vwap, _ = _bins(sess["mini"], shift, date, large_mini)
        full, _, _ = _bins(sess.get("full") or [], shift, date,
                           large_full)
        full_secs = sorted({int(t["time"]) + shift
                            for t in (sess.get("full") or [])})
        full_sod = sorted(s % 86400 for s in full_secs)
        for k in sorted(mini):
            b = mini[k]
            tot = b["buy"] + b["sell"]
            if not tot or abs(b["buy"] - b["sell"]) * 5 < tot:
                continue
            if k + 21 >= END:
                continue
            side = 1 if b["buy"] > b["sell"] else -1
            outcomes = {}
            entry = vwap.get(k + 11)
            for h in HORIZONS:
                exit_ = vwap.get(k + 11 + h)
                outcomes[str(h)] = (
                    {"entry": entry, "exit": exit_}
                    if entry and exit_ else None)
            paired_delay = None
            later = [s for s in full_sod if s >= k + 10]
            if k in full and later:
                paired_delay = later[0] - (k + 10)
            events.append({
                "session_date": date, "k": k, "side": side,
                "features_mini": _features(mini, k, tick_size),
                "features_paired": _features(mini, k, tick_size,
                                             full),
                "paired_available": paired_delay is not None,
                "paired_delay_s": paired_delay,
                "mini_delay_s": 0, "outcomes": outcomes})
    return events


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
    report = {"version": VERSION, "asset": asset,
              "criteria_preregistered": CRITERIA,
              "sessions": dates, "events": len(events),
              "paired_available": sum(e["paired_available"]
                                      for e in events),
              "coverage_gain_frac": None, "tracks": {},
              "orders_sent": 0, "promotion_approved": False}
    if events:
        report["coverage_gain_frac"] = (
            1 - report["paired_available"] / len(events))
    delays = sorted(e["paired_delay_s"] for e in events
                    if e["paired_delay_s"] is not None)
    report["paired_delay_s_median"] = (
        delays[len(delays) // 2] if delays else None)
    for track, key in (("mini_only", "features_mini"),
                       ("paired", "features_paired")):
        pool = [e for e in events
                if track == "mini_only" or e["paired_available"]]
        report["tracks"][track] = {}
        for h in HORIZONS:
            pairs, nets, sess_used = [], [], set()
            for i in range(3, len(dates) - 1):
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
                "model": "rf_original" if have_sk else "constant_only"}
    # veredito pelos criterios pre-fixados (mini-only, melhor h)
    verdict = {"challenger": None, "reasons": []}
    gain = report["coverage_gain_frac"] or 0.0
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
    check(any(not e["paired_available"] for e in events)
          and all(e["mini_delay_s"] == 0 for e in events),
          "mini-only nao espera cheio cobertura maior")
    check(all(len(e["features_mini"]) == len(FEATURES_MINI)
              and len(e["features_paired"]) == len(FEATURES_PAIRED)
              for e in events), "features persistencia delta vol")
    rep = evaluate(events)
    check(rep["coverage_gain_frac"] > 0
          and rep["paired_delay_s_median"] is not None
          and rep["orders_sent"] == 0
          and rep["promotion_approved"] is False,
          "avaliacao cobertura atraso sem promocao")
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
