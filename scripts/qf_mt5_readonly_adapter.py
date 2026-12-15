#!/usr/bin/env python3
"""Adaptador MT5 SOMENTE LEITURA v2 para QuantumFlow (fail-closed).

Chat 7721636912: array estruturado NumPy real de copy_ticks_range/from
por nomes de campo (simbolo externo, volume_real preservado, flags
obrigatorias, sem zero silencioso); timestamps iguais aceitos em ordem
de captura; cotacoes e negocios separados por flags (BUY/SELL so com
lado inequivoco, senao desconhecido); coletor prospectivo de snapshots
de book (add/get/release) sem inventar historico incremental/OFI;
gate estrutural de integridade; fixture fixa independente.
Nenhuma superficie de ordem. Sem features QF016 completas: ABSTAIN.
"""
import hashlib, json, math, re, time
from dataclasses import dataclass

SCHEMA_VERSION = "qf-mt5-events-v3"
ADAPTER_VERSION = "qf-mt5-readonly-v3"
_SYMBOL_RE = re.compile(r"^(WIN|WDO|IND|DOL)([A-Z]\d{2})$")
_ASSET = {"WIN": "WIN", "IND": "WIN", "WDO": "WDO", "DOL": "WDO"}
# Constantes TICK_FLAG_* da API MT5.
FLAG_BID, FLAG_ASK, FLAG_LAST = 2, 4, 8
FLAG_VOLUME, FLAG_BUY, FLAG_SELL = 16, 32, 64
_KNOWN_FLAGS = FLAG_BID | FLAG_ASK | FLAG_LAST | FLAG_VOLUME | FLAG_BUY | FLAG_SELL
_REQUIRED_FIELDS = ("time", "bid", "ask", "last", "volume",
                    "time_msc", "flags", "volume_real")
_READ_ONLY_CALLS = ("copy_ticks_from", "copy_ticks_range", "symbol_info",
                    "symbol_info_tick", "copy_rates_from",
                    "market_book_add", "market_book_get", "market_book_release")

def _scalar(v):
    """Converte escalar NumPy/Python explicitamente (item/tolist)."""
    if hasattr(v, "item"):
        return v.item()
    return v

@dataclass(frozen=True)
class MT5Tick:
    symbol: str; seq: int; time: int; time_msc: int
    bid: float; ask: float; last: float
    volume: int; volume_real: float; flags: int

    @property
    def asset(self): return _ASSET[_SYMBOL_RE.match(self.symbol).group(1)]
    @property
    def is_trade(self): return bool(self.flags & (FLAG_LAST | FLAG_VOLUME))
    @property
    def is_quote(self): return bool(self.flags & (FLAG_BID | FLAG_ASK))
    @property
    def aggressor(self):
        """BUY/SELL so em negocio com exatamente um lado; senao None."""
        if not self.is_trade:
            return None
        buy, sell = bool(self.flags & FLAG_BUY), bool(self.flags & FLAG_SELL)
        if buy == sell:  # ausente ou conflito: desconhecido
            return None
        return "BUY" if buy else "SELL"

def _row_to_dict(row):
    names = getattr(getattr(row, "dtype", None), "names", None)
    if names:  # numpy.void de array estruturado: por nome de campo
        return {n: _scalar(row[n]) for n in names}
    if isinstance(row, dict):
        return {k: _scalar(v) for k, v in row.items()}
    raise ValueError("tick_malformado")

def parse_tick(raw, *, symbol, seq):
    """Linha copy_ticks_* + simbolo externo -> MT5Tick; sem zero silencioso."""
    if not isinstance(symbol, str) or not _SYMBOL_RE.fullmatch(symbol):
        raise ValueError("simbolo_invalido")
    d = _row_to_dict(raw)
    missing = [f for f in _REQUIRED_FIELDS if f not in d]
    if missing:
        raise ValueError(f"campos_ausentes:{','.join(missing)}")
    t, tmsc = d["time"], d["time_msc"]
    if type(t) is not int or type(tmsc) is not int or t <= 0 or tmsc <= 0:
        raise ValueError("timestamp_invalido")
    if abs(tmsc // 1000 - t) > 1:
        raise ValueError("time_time_msc_divergentes")
    bid, ask, last = d["bid"], d["ask"], d["last"]
    vol, vol_real, flags = d["volume"], d["volume_real"], d["flags"]
    for v in (bid, ask, last, vol_real):
        if isinstance(v, bool) or not isinstance(v, (int, float)) \
                or not math.isfinite(v):
            raise ValueError("valor_nao_finito")
    if type(vol) is not int or vol < 0 or vol_real < 0:
        raise ValueError("volume_invalido")
    if bid <= 0 or ask < bid or last < 0:
        raise ValueError("preco_invalido")
    if type(flags) is not int or flags <= 0 or flags & ~_KNOWN_FLAGS:
        raise ValueError("flags_invalidas")
    if flags & FLAG_LAST and last <= 0:
        raise ValueError("negocio_sem_preco")
    return MT5Tick(symbol, seq, t, tmsc, float(bid), float(ask),
                   float(last), vol, float(vol_real), flags)

def parse_events(raw, *, symbol):
    """Array estruturado NumPy ou lista de dicts; ordem de captura.

    Timestamps iguais sao legitimos e preservados (seq). Tempo
    decrescente = reordenacao: rejeitado, nunca reordenado em silencio.
    """
    names = getattr(getattr(raw, "dtype", None), "names", None)
    if names is not None:
        missing = [f for f in _REQUIRED_FIELDS if f not in names]
        if missing:
            raise ValueError(f"campos_ausentes:{','.join(missing)}")
        rows = list(raw)
    else:
        rows = list(raw)
    if not rows:
        raise ValueError("sem_eventos")
    ticks = tuple(parse_tick(r, symbol=symbol, seq=i)
                  for i, r in enumerate(rows))
    times = [t.time_msc for t in ticks]
    if any(b < a for a, b in zip(times, times[1:])):
        raise ValueError("reordenacao_detectada")
    return ticks

def integrity_report(ticks, *, expected_from_msc=None, expected_to_msc=None,
                     silence_threshold_ms=None, completeness_evidence=None):
    """Silencio observado != perda; cobertura exige evidencia independente.

    completeness_evidence: dict com source/reference/sha256 de fonte
    independente (ex.: auditoria B3/Profit ou COPY_TICKS_TRADE vs ALL)
    atestando completude na janela valida. Booleano nao basta.
    """
    times = [t.time_msc for t in ticks]
    keys = [(t.time_msc, t.bid, t.ask, t.last, t.volume_real, t.flags)
            for t in ticks]
    silences = []
    if silence_threshold_ms is not None:
        if not isinstance(silence_threshold_ms,(int,float)) or silence_threshold_ms<=0:
            raise ValueError("limiar_silencio_invalido")
        silences = [{"after_seq": i, "silence_ms": b - a,
                     "interpretacao": "silencio_observado_nao_prova_perda"}
                for i, (a, b) in enumerate(zip(times, times[1:]))
                if b - a > silence_threshold_ms]
    coverage = "desconhecida"
    window_valid = (isinstance(expected_from_msc,int)
        and isinstance(expected_to_msc,int)
        and 0 < expected_from_msc < expected_to_msc)
    ev = completeness_evidence
    ev_ok = isinstance(ev,dict) and all(
        isinstance(ev.get(k),str) and ev.get(k)
        for k in ("source","reference","sha256")) \
        and len(ev.get("sha256",""))==64
    if window_valid and ev_ok:
        coverage = "comprovada" if times[0] <= expected_from_msc \
            and times[-1] >= expected_to_msc else "incompleta"
    elif expected_from_msc is not None or expected_to_msc is not None:
        coverage = "janela_ou_evidencia_invalida"
    trades = [t for t in ticks if t.is_trade]
    sided = [t for t in trades if t.aggressor]
    return {
        "n_events": len(ticks), "n_trades": len(trades),
        "n_quotes": sum(1 for t in ticks if t.is_quote and not t.is_trade),
        "equal_timestamps": sum(1 for a, b in zip(times, times[1:]) if a == b),
        "exact_repeats": len(keys) - len(set(keys)),
        "reordering": any(b < a for a, b in zip(times, times[1:])),
        "observed_silences": tuple(silences), "coverage": coverage,
        "aggressor_coverage": (len(sided) / len(trades)) if trades else None,
        "aggressor_conflicts": sum(
            1 for t in trades
            if (t.flags & FLAG_BUY) and (t.flags & FLAG_SELL)),
        "trade_volume_real": sum(t.volume_real for t in trades),
        "buy_volume_real": sum(t.volume_real for t in sided
                               if t.aggressor == "BUY"),
        "sell_volume_real": sum(t.volume_real for t in sided
                                if t.aggressor == "SELL"),
        "flag_diagnostics": {
            "side_without_trade": sum(1 for t in ticks
                if (t.flags & (FLAG_BUY|FLAG_SELL)) and not t.is_trade),
            "trade_zero_volume": sum(1 for t in trades
                if t.volume==0 or t.volume_real==0),
            "volume_inconsistent": sum(1 for t in trades
                if (t.volume==0) != (t.volume_real==0)),
            "aggressor_semantics": "indicacao_provedor_nao_validada",
        },
    }

def integrity_gate(report, *, min_aggressor_coverage=1.0):
    """Gate estrutural: PASS/BLOCK com motivos; nao e gate de ordem."""
    reasons = []
    if report["reordering"]:
        reasons.append("reordenacao")
    if report["coverage"] != "comprovada":
        reasons.append(f"cobertura_{report['coverage']}")
    if report.get("observed_silences"):
        reasons.append("silencio_observado_requer_investigacao")
    cov = report["aggressor_coverage"]
    if cov is None or cov < min_aggressor_coverage:
        reasons.append("agressor_incompleto")
    if report["aggressor_conflicts"]:
        reasons.append("agressor_conflitante")
    return {"verdict": "BLOCK" if reasons else "PASS",
            "reasons": tuple(reasons)}

def canonical_events(ticks):
    return {"schema_version": SCHEMA_VERSION, "adapter_version": ADAPTER_VERSION,
            "symbol": ticks[0].symbol, "asset": ticks[0].asset,
            "events": [vars(t) for t in ticks]}

def events_sha256(ticks):
    blob = json.dumps(canonical_events(ticks), sort_keys=True,
                      separators=(",", ":")).encode()
    return hashlib.sha256(blob).hexdigest()

def decide(ticks, *, book_snapshots=(), **integrity_kw):
    """ABSTAIN enquanto features QF016 obrigatorias indisponiveis."""
    report = integrity_report(ticks, **integrity_kw)
    gate = integrity_gate(report)
    reasons = []
    if gate["verdict"] == "BLOCK":
        reasons.append("gate_integridade_block")
    if not book_snapshots:
        reasons.append("mt5_sem_book_snapshots")
    reasons.append("features_qf016_nao_completas")
    return {"decision": "ABSTAIN", "reasons": tuple(reasons),
            "integrity": report, "gate": gate,
            "order": None, "executable": False, "order_permission": False,
            "events_sha256": events_sha256(ticks)}

@dataclass(frozen=True)
class BookSnapshot:
    symbol: str; captured_at_msc: int; levels: tuple
    empty: bool = False; latency_ms: float = 0.0
    release_ok: bool = True

def collect_book_snapshots(mt5, symbol, *, n_snapshots, clock_msc=None,
                           sleep=time.sleep, interval_s=0.0, max_depth=200):
    """Coletor prospectivo market_book_add/get/release (somente leitura).

    Snapshot nao e historico incremental nem OFI. Release sempre.
    """
    if not _SYMBOL_RE.fullmatch(symbol or ""):
        raise ValueError("simbolo_invalido")
    if type(n_snapshots) is not int or not (1 <= n_snapshots <= 10000):
        raise ValueError("n_snapshots_invalido")
    if not isinstance(interval_s,(int,float)) or isinstance(interval_s,bool) \
            or not math.isfinite(interval_s) or not (0 <= interval_s <= 60):
        raise ValueError("intervalo_invalido")
    if type(max_depth) is not int or not (1 <= max_depth <= 1000):
        raise ValueError("profundidade_invalida")
    clock = clock_msc or (lambda: int(time.time() * 1000))
    if not mt5.market_book_add(symbol):
        raise ValueError("market_book_add_falhou")
    snaps, last_t = [], None
    release_ok = True
    try:
        for _ in range(n_snapshots):
            t0 = time.monotonic()
            raw = mt5.market_book_get(symbol)
            if raw is None:
                raise ValueError("market_book_get_falhou")
            levels = []
            for lv in raw:
                if isinstance(lv,(tuple,list)):
                    if len(lv) < 3: raise ValueError("nivel_book_invalido")
                    d={"type":lv[0],"price":lv[1],"volume":lv[2],
                       "volume_dbl":lv[3] if len(lv)>3 else None}
                else:
                    d=_row_to_dict(lv)
                typ, price, vol = _scalar(d.get("type")), _scalar(d.get("price")), _scalar(d.get("volume"))
                vol_dbl=_scalar(d.get("volume_dbl", d.get("volume_real")))
                if type(typ) is not int or typ not in (1,2) \
                        or isinstance(price,bool) or not isinstance(price,(int,float)) \
                        or not math.isfinite(price) or price<=0 \
                        or isinstance(vol,bool) or not isinstance(vol,(int,float)) \
                        or not math.isfinite(vol) or vol<0 \
                        or (vol_dbl is not None and (isinstance(vol_dbl,bool)
                            or not isinstance(vol_dbl,(int,float))
                            or not math.isfinite(vol_dbl) or vol_dbl<0)):
                    raise ValueError("nivel_book_invalido")
                levels.append((typ,float(price),float(vol),
                               None if vol_dbl is None else float(vol_dbl)))
            t = clock()
            if last_t is not None and t < last_t:
                raise ValueError("relogio_book_reordenado")
            last_t = t
            if len(levels) > max_depth:
                raise ValueError("profundidade_excedida")
            bids=[x[1] for x in levels if x[0]==2]
            asks=[x[1] for x in levels if x[0]==1]
            if bids and asks and max(bids) > min(asks):
                raise ValueError("book_cruzado")
            latency=(time.monotonic()-t0)*1000.0
            snaps.append(BookSnapshot(symbol,t,tuple(levels),
                empty=not levels, latency_ms=latency))
            if interval_s:
                sleep(interval_s)
    finally:
        try:
            release_ok = bool(mt5.market_book_release(symbol))
        except Exception:
            release_ok = False
    if not release_ok:
        raise ValueError("market_book_release_falhou")
    return tuple(snaps)

QF016_FEATURE_MAP = tuple(
    {"feature": f, "available_from_mt5": False,
     "source": "tape_original_cheio_mini", "unit": "feature_qf016",
     "window": "janela_scan_original"}
    for f in ("mini_imbalance_aligned","mini_log_total",
      "mini_large_lot_imbalance_aligned","side",
      "mini_hist_log_speed_current","mini_hist_present_1",
      "mini_hist_imbalance_1","mini_hist_log_speed_1",
      "mini_hist_speed_delta_1","mini_hist_present_2",
      "mini_hist_imbalance_2","mini_hist_log_speed_2",
      "mini_hist_speed_delta_2","mini_hist_persistence",
      "full_imbalance_aligned","full_log_total",
      "full_large_lot_imbalance_aligned","full_hist_log_speed_current",
      "full_hist_present_1","full_hist_imbalance_1",
      "full_hist_log_speed_1","full_hist_speed_delta_1",
      "full_hist_present_2","full_hist_imbalance_2",
      "full_hist_log_speed_2","full_hist_speed_delta_2",
      "full_hist_persistence"))

def parity_harness(reference_records, original_engine):
    """Chama motor original em registros de referencia; sem reconstruir.

    original_engine(record)->dict com decision/features; compara
    literalmente e reporta diffs. Nao treina, nao promove sinal.
    """
    if not callable(original_engine):
        raise ValueError("motor_original_nao_chamavel")
    rows=[]
    for rec in reference_records:
        out=original_engine(rec)
        if not isinstance(out,dict) or "decision" not in out:
            raise ValueError("saida_motor_invalida")
        expected=rec.get("expected") if isinstance(rec,dict) else None
        diffs=[]
        if isinstance(expected,dict):
            for k,v in expected.items():
                if out.get(k)!=v: diffs.append(k)
        rows.append({"decision":out["decision"],"diffs":tuple(diffs),
                     "match":not diffs})
    return {"n":len(rows),"matches":sum(r["match"] for r in rows),
            "rows":tuple(rows),"order":None,"executable":False}

# Fixture fixa INDEPENDENTE (esperado literal, nao derivado de decide()).
GOLDEN_RAW = (
    {"time": 1765278000, "bid": 170000.0, "ask": 170005.0,
     "last": 170000.0, "volume": 10, "time_msc": 1765278000000,
     "flags": FLAG_BID | FLAG_ASK | FLAG_LAST | FLAG_VOLUME | FLAG_BUY,
     "volume_real": 10.0},
    {"time": 1765278000, "bid": 170005.0, "ask": 170010.0,
     "last": 0.0, "volume": 0, "time_msc": 1765278000000,
     "flags": FLAG_BID | FLAG_ASK, "volume_real": 0.0},
    {"time": 1765278001, "bid": 170005.0, "ask": 170010.0,
     "last": 170010.0, "volume": 5, "time_msc": 1765278001000,
     "flags": FLAG_LAST | FLAG_VOLUME | FLAG_SELL, "volume_real": 5.0},
)
GOLDEN_EXPECTED = {
    "decision": "ABSTAIN", "order": None,
    "n_events": 3, "n_trades": 2, "n_quotes": 1,
    "equal_timestamps": 1, "exact_repeats": 0,
    "trade_volume_real": 15.0, "buy_volume_real": 10.0,
    "sell_volume_real": 5.0, "aggressor_coverage": 1.0,
    "coverage": "desconhecida", "gate_verdict": "BLOCK",
}

def _self_test():
    import unittest
    class T(unittest.TestCase):
        def test_golden_independente(self):
            ticks = parse_events(GOLDEN_RAW, symbol="WINZ26")
            d = decide(ticks)
            e = GOLDEN_EXPECTED
            self.assertEqual(d["decision"], e["decision"])
            self.assertIsNone(d["order"])
            for k in ("n_events", "n_trades", "n_quotes", "equal_timestamps",
                      "exact_repeats", "trade_volume_real", "buy_volume_real",
                      "sell_volume_real", "aggressor_coverage", "coverage"):
                self.assertEqual(d["integrity"][k], e[k], k)
            self.assertEqual(d["gate"]["verdict"], e["gate_verdict"])
        def test_numpy_structured_array(self):
            import numpy as np
            dt = np.dtype([("time", "i8"), ("bid", "f8"), ("ask", "f8"),
                           ("last", "f8"), ("volume", "u8"),
                           ("time_msc", "i8"), ("flags", "u4"),
                           ("volume_real", "f8")])
            arr = np.array([(r["time"], r["bid"], r["ask"], r["last"],
                             r["volume"], r["time_msc"], r["flags"],
                             r["volume_real"]) for r in GOLDEN_RAW], dtype=dt)
            ticks = parse_events(arr, symbol="WINZ26")
            self.assertEqual([t.seq for t in ticks], [0, 1, 2])
            self.assertEqual(ticks[0].aggressor, "BUY")
            self.assertIsNone(ticks[1].aggressor)  # cotacao
            self.assertEqual(ticks[2].aggressor, "SELL")
            dt2 = np.dtype([(n, dt.fields[n][0]) for n in dt.names
                            if n != "flags"])
            with self.assertRaises(ValueError):
                parse_events(np.zeros(1, dtype=dt2), symbol="WINZ26")
        def test_sem_zero_silencioso(self):
            for drop in ("flags", "volume_real", "time_msc"):
                row = {k: v for k, v in GOLDEN_RAW[0].items() if k != drop}
                with self.assertRaises(ValueError):
                    parse_events([row], symbol="WINZ26")
        def test_adversarial(self):
            cases = [
                [GOLDEN_RAW[2], GOLDEN_RAW[0]],               # reordenacao
                [dict(GOLDEN_RAW[0], flags=0)],               # flags zero
                [dict(GOLDEN_RAW[0], flags=FLAG_LAST, last=0.0)],
                [dict(GOLDEN_RAW[0], ask=1.0)],               # crossed
                [dict(GOLDEN_RAW[0], volume_real=float("inf"))],
            ]
            for bad in cases:
                with self.assertRaises(ValueError):
                    parse_events(bad, symbol="WINZ26")
            # conflito BUY+SELL: agressor desconhecido, gate BLOCK
            conf = [dict(GOLDEN_RAW[0],
                         flags=FLAG_LAST | FLAG_VOLUME | FLAG_BUY | FLAG_SELL)]
            d = decide(parse_events(conf, symbol="WINZ26"))
            self.assertEqual(d["integrity"]["aggressor_conflicts"], 1)
            self.assertEqual(d["gate"]["verdict"], "BLOCK")
            # volume de cotacao nao soma como negocio
            q = [dict(GOLDEN_RAW[1], volume=99, volume_real=99.0)]
            r = integrity_report(parse_events(q, symbol="WINZ26"))
            self.assertEqual(r["trade_volume_real"], 0.0)
        def test_book_collector(self):
            calls = []
            class FakeMT5:
                def market_book_add(self, s): calls.append(("add", s)); return True
                def market_book_get(self, s):
                    calls.append(("get", s)); return [(2, 170000.0, 10),
                                                      (1, 170005.0, 7)]
                def market_book_release(self, s):
                    calls.append(("release", s)); return True
            times = iter([1000, 1500])
            snaps = collect_book_snapshots(
                FakeMT5(), "INDZ26", n_snapshots=2,
                clock_msc=lambda: next(times))
            self.assertEqual(len(snaps), 2)
            self.assertEqual(snaps[0].levels[0], (2, 170000.0, 10.0, None))
            self.assertEqual(calls[-1][0], "release")
        def test_silencio_e_cobertura(self):
            ticks=parse_events(GOLDEN_RAW,symbol="WINZ26")
            r=integrity_report(ticks,silence_threshold_ms=1)
            self.assertEqual(len(r["observed_silences"]),1)
            self.assertEqual(r["coverage"],"desconhecida")
            r2=integrity_report(ticks,expected_from_msc=1765278000000,
                expected_to_msc=1765278001000,completeness_evidence={
                "source":"B3","reference":"audit","sha256":"a"*64})
            self.assertEqual(r2["coverage"],"comprovada")
            self.assertEqual(len(QF016_FEATURE_MAP),27)
            h=parity_harness([{"expected":{"decision":"ABSTAIN"}}],
                lambda rec: {"decision":"ABSTAIN"})
            self.assertEqual(h["matches"],1)
        def test_no_order_surface(self):
            for name in ("order_send", "buy", "sell", "submit", "execute"):
                self.assertNotIn(name, globals())
    result = unittest.TextTestRunner(verbosity=2).run(
        unittest.defaultTestLoader.loadTestsFromTestCase(T))
    return 0 if result.wasSuccessful() else 1

if __name__ == "__main__":
    raise SystemExit(_self_test())
