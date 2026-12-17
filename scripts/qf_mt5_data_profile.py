#!/usr/bin/env python3
"""Perfil de dados MT5 versionado + comparador feature-level vs Profit.

Chat 7738447757/7738729120: ProfitChart congelado (referencia historica
opcional); trilha MT5 separada reutilizando features QF008 compativeis.
Somente leitura/diagnostico: sem fit, sem inferencia liberada, sem ordem.

Criterios MT5 documentados (qf-mt5-data-profile-v2):
- flags brutas preservadas; bits conhecidos 0x7E; bit desconhecido
  (ex. 0x400 Clear Demo) NUNCA removido/mascarado silenciosamente:
  contado em qualidade e mantido no registro; semantica desconhecida.
- BUY+SELL simultaneo = ambiguo: sem lado atribuido, fora dos bins
  com lado, contado a parte. Negocio sem BUY/SELL idem.
- Cotacao (BID/ASK sem LAST/VOLUME) nao e negocio: fora dos bins.
- Negocio: bit LAST ou VOLUME, last>0, quantidade = volume_real>0
  (volume inteiro registrado em qualidade; divergencia contada).
- Relogio por evidencia declarada: segundo de sessao =
  (epoch_bruto + shift_declarado) mod 86400; nenhum shift assumido
  (shift e parametro obrigatorio com rotulo de hipotese). Melhor
  hipotese em comparacao NAO valida relogio nem agressor.
- Bins 10s alinhados ao relogio de sessao (k = segundo - segundo%10),
  janela QF008 [09:15,14:00) America/Sao_Paulo declarada pelo chamador;
  bin = [buy, sell, large_buy, large_sell], lote grande mini>=250 /
  cheio>=100 (original QF008). Precos por segundo: VWAP acumulada
  [soma(preco*qtd), soma(qtd)] apenas de negocios com lado.
- Features: base()/history() originais de profit_rf_confidence sobre
  os bins; candidato original |buy-sell|*5 >= buy+sell, k+21<END.
  WIN MBO/OFI nao e simulado por snapshots; QF008 WDO nao exige MBO.
"""
import argparse, json, math, re, statistics
from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo
from collections import Counter, defaultdict

from profit_rf_confidence import base, history
from profit_rf_pilot import START, END
from qf_mt5_flags_diagnostic import diagnose_events

PROFILE_VERSION = "qf-mt5-data-profile-v3"
SESSION_TZ = ZoneInfo("America/Sao_Paulo")
LARGE_LOT = {"mini": 250, "full": 100}
CRITERIA = {
    "profile_version": PROFILE_VERSION,
    "flags": "raw preservadas; known=raw&0x7E; unknown=raw&~0x7E contado, nunca removido; 0x400 semantica desconhecida",
    "ambiguous_buy_sell": "sem lado, fora dos bins com lado, contado a parte",
    "quotes": "BID/ASK sem LAST/VOLUME nao sao negocios",
    "trade": "bit LAST|VOLUME, last>0, quantidade inteira volume==volume_real>0",
    "structural": "so structural_accepted do diagnostico acumula; invalidas/cruzadas excluidas e contadas por motivo",
    "session_date": "data explicita obrigatoria; linha de outra data excluida/contada, sem juntar datas via mod 86400",
    "symbol_role": "mini=WIN/WDO, full=IND/DOL, contrato [A-Z]\\d\\d obrigatorio",
    "clock": "epoch_bruto+shift_declarado=instant UTC; data/segundo de sessao em America/Sao_Paulo; Clear rotulo BRT shift=+10800",
    "bins": "10s alinhados; [buy,sell,large_buy,large_sell]; lote grande mini>=250 cheio>=100; janela [09:15,14:00)",
    "features": "base/history originais QF008; candidato |d|*5>=total e k+21<END",
    "mbo_ofi": "nao imputado; snapshots nao simulam MBO WIN",
    "gate_released": False, "fit_executed": False, "order_surface": False,
}


def _quantiles(values):
    if not values:
        return {"n": 0}
    s = sorted(values)
    def q(p):
        return s[min(len(s) - 1, int(p * len(s)))]
    return {"n": len(s), "min": s[0], "p50": q(.5), "p90": q(.9),
            "p99": q(.99), "max": s[-1], "mean": sum(s) / len(s)}


_SYMBOL_RE = re.compile(r"^(WIN|WDO|IND|DOL)([A-Z]\d{2})$")
_ROLE_PREFIX = {"mini": ("WIN", "WDO"), "full": ("IND", "DOL")}


def build_bins(rows, *, symbol, role, shift_seconds, hypothesis, session_date):
    """rows copy_ticks_* -> bins 10s QF008-compativeis + qualidade.

    Chat 7738918795: so linhas structural_accepted do diagnostico
    acumulam (invalidas/cruzadas excluidas e contadas por motivo);
    time/time_msc validados; session_date explicita obrigatoria
    (outra data excluida, nunca juntada via mod 86400);
    simbolo/contrato/role validados; quantidade inteira exigida
    (volume == volume_real, inteiro > 0); unknown registrado e
    nunca removido; ambiguo BUY+SELL/sem lado fora, sem lado inventado.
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
    ticks = diag["records"]
    bins, prices = defaultdict(lambda: [0.0] * 4), defaultdict(lambda: [0.0, 0.0])
    quality = Counter()
    volumes, unknown_hist = [], Counter()
    rejected_by_reason = Counter()
    for t in ticks:
        quality["rows"] += 1
        if t["flags_unknown"]:
            quality["rows_unknown_flags"] += 1
            unknown_hist[t["flags_unknown"]] += 1
        if not t["structural_accepted"]:
            quality["structural_rejected"] += 1
            for r in t["structural_reasons"]:
                rejected_by_reason[r] += 1
            if "preco_cruzado_bid_maior_ask" in t["structural_reasons"]:
                quality["crossed_price_rejected"] += 1
            continue
        quality["structural_accepted"] += 1
        if (type(t["time"]) is not int or type(t["time_msc"]) is not int
                or t["time"] <= 0 or t["time_msc"] <= 0
                or abs(t["time_msc"] // 1000 - t["time"]) > 1):
            quality["invalid_time_or_time_msc"] += 1; continue
        dt = datetime.fromtimestamp(t["time"] + shift_seconds, tz=timezone.utc).astimezone(SESSION_TZ)
        if dt.date() != sess:
            quality["other_session_date"] += 1; continue
        sec = dt.hour * 3600 + dt.minute * 60 + dt.second
        if t["event_type"] == "quote":
            quality["quotes"] += 1; continue
        if t["event_type"] not in ("trade", "trade_quote"):
            quality["non_trade"] += 1; continue
        if t["aggressor"] is None:
            quality["ambiguous_or_noside_trades"] += 1; continue
        qty = t["volume_real"]
        if (not t["last"] or t["last"] <= 0 or qty is None or qty <= 0
                or qty != int(qty) or t["volume"] != int(qty)):
            quality["invalid_trade_price_or_qty"] += 1; continue
        qty = int(qty)
        if not START <= sec < END:
            quality["outside_window"] += 1; continue
        j = 0 if t["aggressor"] == "BUY" else 1
        a = bins[sec - sec % 10]
        a[j] += qty
        if qty >= LARGE_LOT[role]:
            a[j + 2] += qty
        pr = prices[sec]; pr[0] += t["last"] * qty; pr[1] += qty
        volumes.append(qty)
        quality["sided_trades_in_bins"] += 1
        quality["sided_volume_" + t["aggressor"].lower()] += qty
    return {"symbol": symbol, "role": role, "hypothesis": hypothesis,
            "shift_seconds": shift_seconds, "session_date": session_date,
            "criteria": CRITERIA,
            "bins": {int(k): v for k, v in sorted(bins.items())},
            "prices": {int(k): v for k, v in sorted(prices.items())},
            "quality": dict(quality),
            "structural_rejected_by_reason": dict(sorted(rejected_by_reason.items())),
            "unknown_flags_histogram": {str(k): v for k, v in sorted(unknown_hist.items())},
            "trade_volume_distribution": _quantiles(volumes)}


def candidates(mini_bins):
    out = {}
    for k, a in sorted(mini_bins.items()):
        d, v = a[0] - a[1], a[0] + a[1]
        if v > 0 and abs(d) * 5 >= v and k + 21 < END:
            out[int(k)] = 1 if d > 0 else -1
    return out


def feature_vectors(mini_bins, full_bins, k, side):
    x = base(mini_bins[k], side) + [side]
    return {"mini_original": x,
            "paired_original": x + base(full_bins[k], side) if k in full_bins else None,
            "mini_extended": x + history(mini_bins, k, side),
            "paired_extended": (x + history(mini_bins, k, side)
                                + base(full_bins[k], side)
                                + history(full_bins, k, side)) if k in full_bins else None}


def _bias_mae(pairs):
    if not pairs:
        return {"n": 0, "bias_mt5_minus_profit": None, "mae": None,
                "mean_abs_rel_error": None}
    diffs = [m - p for m, p in pairs]
    rel = [abs(m - p) / abs(p) for m, p in pairs if p]
    return {"n": len(pairs), "bias_mt5_minus_profit": sum(diffs) / len(diffs),
            "mae": sum(abs(d) for d in diffs) / len(diffs),
            "mean_abs_rel_error": sum(rel) / len(rel) if rel else None}


def compare_feature_level(mt5_mini, mt5_full, profit_mini, profit_full):
    """Bins alinhados MT5 vs Profit: vies/MAE/sinal/candidatos/features.

    profit_*_bins: dict k->[buy,sell,large_buy,large_sell] (scan original).
    Correspondencia de features NAO valida agressor/relogio nem libera gate.
    """
    fields = ("buy", "sell", "large_buy", "large_sell", "total", "delta", "imbalance")
    def vals(a):
        total = a[0] + a[1]
        return (a[0], a[1], a[2], a[3], total, a[0] - a[1],
                (a[0] - a[1]) / total if total else 0.0)
    result = {}
    for name, mb, pb in (("mini", mt5_mini, profit_mini), ("full", mt5_full, profit_full)):
        keys = sorted(set(mb) | set(pb))
        both = [k for k in keys if k in mb and k in pb]
        sign_pairs = [(vals(mb[k])[6], vals(pb[k])[6]) for k in both]
        result[name] = {
            "bins_mt5": len(mb), "bins_profit": len(pb), "bins_both": len(both),
            "bins_only_mt5": len(set(mb) - set(pb)),
            "bins_only_profit": len(set(pb) - set(mb)),
            "fields": {f: _bias_mae([(vals(mb[k])[i], vals(pb[k])[i]) for k in both])
                       for i, f in enumerate(fields)},
            "imbalance_sign_agreement": (
                sum(1 for m, p in sign_pairs if (m > 0) == (p > 0) and m and p)
                / sum(1 for m, p in sign_pairs if m and p)
                if any(m and p for m, p in sign_pairs) else None),
        }
    cm, cp = candidates(mt5_mini), candidates(profit_mini)
    common = sorted(set(cm) & set(cp))
    feat = {}
    for arm in ("mini_original", "paired_original", "mini_extended", "paired_extended"):
        pairs_by_idx = defaultdict(list)
        for k in common:
            vm = feature_vectors(mt5_mini, mt5_full, k, cm[k])[arm]
            vp = feature_vectors(profit_mini, profit_full, k, cp[k])[arm]
            if vm is None or vp is None:
                continue
            for i, (m, p) in enumerate(zip(vm, vp)):
                pairs_by_idx[i].append((m, p))
        feat[arm] = [_bias_mae(pairs_by_idx[i]) for i in sorted(pairs_by_idx)]
    result["candidates"] = {
        "mt5": len(cm), "profit": len(cp), "common": len(common),
        "only_mt5": len(set(cm) - set(cp)), "only_profit": len(set(cp) - set(cm)),
        "jaccard": len(common) / len(set(cm) | set(cp)) if cm or cp else None,
        "side_agreement_common": (sum(1 for k in common if cm[k] == cp[k]) / len(common)
                                  if common else None),
        "feature_bias_mae_by_arm": feat}
    result["gate_released"] = False
    result["note"] = "feature-level diagnostico; nao valida agressor/relogio/0x400"
    return result


def _row(epoch, flags, last, qty):
    return {"time": epoch, "bid": last - .5, "ask": last + .5, "last": last,
            "volume": int(qty), "time_msc": epoch * 1000, "flags": flags,
            "volume_real": float(qty)}


def self_test():
    # Fixture rotulada: sessao 2026-12-15, 10:15:00 UTC rotulado shift 0.
    base_epoch = int(datetime(2026, 12, 15, 13, 15, tzinfo=timezone.utc).timestamp())  # 10:15 BRT
    crossed = _row(base_epoch + 5, 1024 + 56, 5640.0, 999)
    crossed["bid"], crossed["ask"] = 5641.0, 5640.5       # cruzado
    frac = _row(base_epoch + 6, 1024 + 56, 5640.0, 10)
    frac["volume"], frac["volume_real"] = 10, 10.5        # qtd nao inteira
    bad_msc = _row(base_epoch + 7, 1024 + 56, 5640.0, 10)
    bad_msc["time_msc"] = (base_epoch + 7 + 3600) * 1000  # divergente
    rows = [_row(base_epoch + 1, 1024 + 56, 5640.0, 300),   # BUY grande, 0x400
            _row(base_epoch + 2, 1024 + 88, 5640.5, 100),   # SELL
            _row(base_epoch + 3, 1024 + 120, 5640.5, 50),   # BUY+SELL ambiguo
            dict(_row(base_epoch + 4, 1026, 5640.0, 0), last=0.0),  # quote
            crossed, frac, bad_msc,
            _row(base_epoch + 86400 + 1, 1024 + 56, 5640.0, 777)]  # outra data
    kw = dict(symbol="WDOF27", role="mini", shift_seconds=0,
              hypothesis="fixture_rotulo_bruto", session_date="2026-12-15")
    built = build_bins(rows, **kw)
    assert built["bins"][36900] == [300.0, 100.0, 300.0, 0.0], built["bins"]
    q = built["quality"]
    assert q["ambiguous_or_noside_trades"] == 1 and q["quotes"] == 1
    assert q["rows_unknown_flags"] == 8  # 0x400 contado, nao removido
    assert q["structural_rejected"] == 2 and q["crossed_price_rejected"] == 1
    assert built["structural_rejected_by_reason"][
        "preco_cruzado_bid_maior_ask"] == 1
    assert q["invalid_trade_price_or_qty"] == 1     # fracionaria fora
    assert q["other_session_date"] == 1             # nao juntou via mod
    for bad in (dict(kw, shift_seconds=None, hypothesis=""),
                dict(kw, session_date="15/12/2026"),
                dict(kw, symbol="DOLF27"),          # full como mini
                dict(kw, symbol="WDO"),             # sem contrato
                dict(kw, shift_seconds=True)):      # bool nao e shift
        try:
            build_bins(rows, **bad)
            raise AssertionError("validacao obrigatoria: " + str(bad))
        except ValueError:
            pass
    profit_mini = {36900: [280, 120, 280, 0], 36910: [10, 200, 0, 0]}
    mt5_mini = {36900: [300.0, 100.0, 300.0, 0.0], 36920: [0.0, 90.0, 0.0, 0.0]}
    full = {36900: [500, 200, 500, 0]}
    cmp_ = compare_feature_level(mt5_mini, full, profit_mini, full)
    assert cmp_["mini"]["bins_both"] == 1
    assert cmp_["mini"]["fields"]["buy"]["bias_mt5_minus_profit"] == 20.0
    assert cmp_["candidates"]["common"] == 1
    assert cmp_["candidates"]["side_agreement_common"] == 1.0
    assert cmp_["gate_released"] is False
    # Regressao Clear 7810281707: rotulo 11:55:55 BRT gravado como
    # epoch-as-UTC + shift 10800 -> instante 14:55:55 UTC -> bin BRT.
    raw = int(datetime(2026, 12, 17, 11, 55, 55, tzinfo=timezone.utc).timestamp())
    clear = build_bins([_row(raw, 1024 + 56, 5640.0, 10),
                        _row(raw + 7505, 1024 + 56, 5640.0, 10)],  # 14:00 BRT
                       symbol="WDOF27", role="mini", shift_seconds=10800,
                       hypothesis="clear_demo_bmf_profit_matched_20261217",
                       session_date="2026-12-17")
    assert list(clear["bins"]) == [11 * 3600 + 55 * 60 + 50], clear
    assert clear["quality"]["outside_window"] == 1
    print("qf_mt5_data_profile self-test 11/11 OK")
    return 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if args.self_test:
        raise SystemExit(self_test())
    print(json.dumps(CRITERIA, indent=2, ensure_ascii=False))
