#!/usr/bin/env python3
"""Parser diagnostico de flags MT5 (Chat 7736334327/7736876985).

Isolado e somente leitura: preserva flags_raw, separa bits conhecidos
(0x7E) de desconhecidos (ex.: 0x400 observado na Clear Demo), classifica
precos por tipo de evento e conta aceitacao estrutural separada da
elegibilidade para inferencia. NAO altera o parser/gate originais, nao
declara bit desconhecido inofensivo, nao atribui lado a conflito
BUY+SELL e nao tem superficie de ordem. Linha estruturalmente
interpretavel com bit desconhecido continua INELEGIVEL para inferencia.
"""
import json, math, re
from collections import Counter
from dataclasses import asdict, dataclass

DIAGNOSTIC_VERSION = "qf-mt5-flags-diagnostic-v1"
FLAG_BID, FLAG_ASK, FLAG_LAST = 2, 4, 8
FLAG_VOLUME, FLAG_BUY, FLAG_SELL = 16, 32, 64
KNOWN_FLAGS_MASK = 0x7E  # 2|4|8|16|32|64, bits documentados MqlTick
_SYMBOL_RE = re.compile(r"^(WIN|WDO|IND|DOL)([A-Z]\d{2})$")
_REQUIRED_FIELDS = ("time", "bid", "ask", "last", "volume",
                    "time_msc", "flags", "volume_real")


def _scalar(v):
    return v.item() if hasattr(v, "item") else v


def _row_to_dict(row):
    names = getattr(getattr(row, "dtype", None), "names", None)
    if names:
        return {n: _scalar(row[n]) for n in names}
    if isinstance(row, dict):
        return {k: _scalar(v) for k, v in row.items()}
    return None


@dataclass(frozen=True)
class DiagnosticTick:
    symbol: str
    seq: int
    time: int | None
    time_msc: int | None
    bid: float | None
    ask: float | None
    last: float | None
    volume: int | None
    volume_real: float | None
    flags_raw: int | None
    flags_known: int | None
    flags_unknown: int | None
    event_type: str            # trade|quote|trade_quote|other|unknown
    aggressor: str | None      # BUY|SELL|None (conflito/ausente = None)
    structural_accepted: bool
    structural_reasons: tuple
    inference_eligible: bool
    eligibility_reasons: tuple
    price_states: tuple


def _finite_number(v):
    return (not isinstance(v, bool) and isinstance(v, (int, float))
            and math.isfinite(v))


def diagnose_tick(raw, *, symbol, seq):
    """Uma linha copy_ticks_* -> diagnostico; nunca levanta por linha ruim."""
    reasons, price_states = [], []
    if not isinstance(symbol, str) or not _SYMBOL_RE.fullmatch(symbol):
        reasons.append("simbolo_invalido")
    d = _row_to_dict(raw)
    if d is None:
        return DiagnosticTick(symbol, seq, None, None, None, None, None,
                              None, None, None, None, None, "unknown", None,
                              False, ("tick_malformado",), False,
                              ("tick_malformado",), ())
    missing = [f for f in _REQUIRED_FIELDS if f not in d]
    if missing:
        reasons.append("campos_ausentes:" + ",".join(missing))

    t, tmsc = d.get("time"), d.get("time_msc")
    if type(t) is not int or type(tmsc) is not int or t <= 0 or tmsc <= 0:
        reasons.append("timestamp_invalido")
        t = t if type(t) is int else None
        tmsc = tmsc if type(tmsc) is int else None
    elif abs(tmsc // 1000 - t) > 1:
        reasons.append("time_time_msc_divergentes")

    bid, ask, last = d.get("bid"), d.get("ask"), d.get("last")
    vol, vol_real, flags = d.get("volume"), d.get("volume_real"), d.get("flags")
    for name, v in (("bid", bid), ("ask", ask), ("last", last),
                    ("volume_real", vol_real)):
        if not _finite_number(v):
            reasons.append(f"valor_nao_finito:{name}")
    if type(vol) is not int or vol < 0:
        reasons.append("volume_invalido")
    if _finite_number(vol_real) and vol_real < 0:
        reasons.append("volume_real_negativo")

    flags_raw = flags if type(flags) is int else None
    if flags_raw is None or flags_raw <= 0:
        reasons.append("flags_invalidas")
        known = unknown = None
        known_bits = 0
    else:
        known = flags_raw & KNOWN_FLAGS_MASK
        unknown = flags_raw & ~KNOWN_FLAGS_MASK
        known_bits = known
        if known == 0:
            reasons.append("sem_bits_conhecidos")

    is_trade = bool(known_bits & (FLAG_LAST | FLAG_VOLUME))
    is_quote = bool(known_bits & (FLAG_BID | FLAG_ASK))
    event_type = ("trade_quote" if is_trade and is_quote else
                  "trade" if is_trade else
                  "quote" if is_quote else
                  "other" if known_bits else "unknown")

    # Precos por tipo de evento: campo sem flag correspondente pode estar
    # zerado (estado distinto, ex. quote sem last); nao preencher ficticio.
    if _finite_number(bid):
        if known_bits & FLAG_BID:
            price_states.append("bid_presente" if bid > 0 else "bid_zerado_com_flag")
            if bid <= 0:
                reasons.append("bid_invalido_com_flag_bid")
        else:
            price_states.append("bid_zerado_sem_flag" if bid == 0
                                else "bid_residual_sem_flag")
            if bid < 0:
                reasons.append("bid_negativo")
    if _finite_number(ask):
        if known_bits & FLAG_ASK:
            price_states.append("ask_presente" if ask > 0 else "ask_zerado_com_flag")
            if ask <= 0:
                reasons.append("ask_invalido_com_flag_ask")
        else:
            price_states.append("ask_zerado_sem_flag" if ask == 0
                                else "ask_residual_sem_flag")
            if ask < 0:
                reasons.append("ask_negativo")
    if (_finite_number(bid) and _finite_number(ask)
            and bid > 0 and ask > 0 and ask < bid):
        price_states.append("bid_ask_cruzado")
        reasons.append("preco_cruzado_bid_maior_ask")
    if _finite_number(last):
        if known_bits & FLAG_LAST:
            price_states.append("last_presente" if last > 0 else "last_zerado_com_flag")
            if last <= 0:
                reasons.append("negocio_sem_preco_last")
        else:
            price_states.append("last_zerado_sem_flag" if last == 0
                                else "last_residual_sem_flag")
            if last < 0:
                reasons.append("last_negativo")

    buy = bool(known_bits & FLAG_BUY)
    sell = bool(known_bits & FLAG_SELL)
    conflict = buy and sell
    aggressor = None
    if is_trade and buy != sell:
        aggressor = "BUY" if buy else "SELL"

    structural = not reasons
    eligibility = []
    if not structural:
        eligibility.append("estruturalmente_rejeitada")
    if unknown:
        eligibility.append("flags_desconhecidas_nao_validadas")
    if conflict:
        eligibility.append("conflito_buy_sell_sem_lado")
    if not is_trade:
        eligibility.append("nao_e_negocio")
    elif aggressor is None and not conflict:
        eligibility.append("agressor_ausente")
    if (buy or sell) and not is_trade:
        eligibility.append("lado_sem_negocio")
    if is_trade and _finite_number(vol_real) and vol_real <= 0:
        eligibility.append("negocio_volume_real_zero")

    return DiagnosticTick(
        symbol=symbol, seq=seq, time=t, time_msc=tmsc,
        bid=float(bid) if _finite_number(bid) else None,
        ask=float(ask) if _finite_number(ask) else None,
        last=float(last) if _finite_number(last) else None,
        volume=vol if type(vol) is int else None,
        volume_real=float(vol_real) if _finite_number(vol_real) else None,
        flags_raw=flags_raw, flags_known=known, flags_unknown=unknown,
        event_type=event_type, aggressor=aggressor,
        structural_accepted=structural,
        structural_reasons=tuple(reasons),
        inference_eligible=structural and not eligibility,
        eligibility_reasons=tuple(eligibility),
        price_states=tuple(price_states))


def diagnose_events(raw, *, symbol):
    """Lote -> registros + contadores estrutural vs elegibilidade."""
    names = getattr(getattr(raw, "dtype", None), "names", None)
    rows = list(raw)
    ticks = tuple(diagnose_tick(r, symbol=symbol, seq=i)
                  for i, r in enumerate(rows))
    times = [t.time_msc for t in ticks if t.time_msc is not None]
    reordering = any(b < a for a, b in zip(times, times[1:]))

    def hist(values):
        return {str(k): v for k, v in sorted(Counter(values).items(),
                                             key=lambda kv: str(kv[0]))}

    counters = {
        "rows": len(ticks),
        "structural_accepted": sum(t.structural_accepted for t in ticks),
        "structural_rejected": sum(not t.structural_accepted for t in ticks),
        "structural_rejected_by_reason": hist(
            r for t in ticks for r in t.structural_reasons),
        "inference_eligible": sum(t.inference_eligible for t in ticks),
        "inference_ineligible": sum(not t.inference_eligible for t in ticks),
        "ineligible_by_reason": hist(
            r for t in ticks for r in t.eligibility_reasons),
        "event_types": hist(t.event_type for t in ticks),
        "flags_raw_histogram": hist(
            t.flags_raw for t in ticks if t.flags_raw is not None),
        "flags_known_histogram": hist(
            t.flags_known for t in ticks if t.flags_known is not None),
        "flags_unknown_histogram": hist(
            t.flags_unknown for t in ticks if t.flags_unknown is not None),
        "rows_with_unknown_flags": sum(1 for t in ticks if t.flags_unknown),
        "buy_sell_conflicts": sum(
            1 for t in ticks
            if t.flags_known is not None
            and (t.flags_known & FLAG_BUY) and (t.flags_known & FLAG_SELL)),
        "aggressor_counts": hist(t.aggressor or "unknown" for t in ticks),
        "price_states": hist(s for t in ticks for s in t.price_states),
        "reordering": reordering,
        "equal_timestamps": sum(1 for a, b in zip(times, times[1:]) if a == b),
    }
    return {"version": DIAGNOSTIC_VERSION, "symbol": symbol,
            "known_flags_mask": KNOWN_FLAGS_MASK,
            "unknown_semantics": "nao_validada_inferencia_bloqueada",
            "counters": counters,
            "records": tuple(asdict(t) for t in ticks),
            "order": None, "executable": False, "order_permission": False}


# Fixture dos valores reais observados (Galego 7736268509), precos
# compativeis com o tipo de evento; 1144 = conflito BUY+SELL.
def _row(flags, *, bid=5640.0, ask=5640.5, last=5640.0, vol=10, seq=0):
    return {"time": 1765278000 + seq, "bid": bid, "ask": ask, "last": last,
            "volume": vol, "time_msc": (1765278000 + seq) * 1000,
            "flags": flags, "volume_real": float(vol)}


FIXTURE_RAW = (
    _row(1112, seq=0),                                  # 1024+88 SELL
    _row(1080, seq=1),                                  # 1024+56 BUY
    _row(1026, last=0.0, vol=0, seq=2),                 # 1024+BID quote
    _row(1028, last=0.0, vol=0, seq=3),                 # 1024+ASK quote
    _row(1144, seq=4),                                  # 1024+120 conflito
    _row(56, seq=5),                                    # BUY sem unknown
    _row(1026, bid=0.0, last=0.0, vol=0, seq=6),        # bid zerado c/ flag
    _row(1026, bid=5641.0, ask=5640.5, last=0.0, vol=0, seq=7),  # cruzado
    _row(1024 + FLAG_LAST, last=0.0, seq=8),            # negocio sem last
)


def _self_test():
    import unittest

    class T(unittest.TestCase):
        def test_fixture_flags_observadas(self):
            out = diagnose_events(FIXTURE_RAW, symbol="WDOF27")
            c, recs = out["counters"], out["records"]
            self.assertEqual(
                [(r["flags_raw"], r["flags_known"], r["flags_unknown"])
                 for r in recs[:5]],
                [(1112, 88, 1024), (1080, 56, 1024), (1026, 2, 1024),
                 (1028, 4, 1024), (1144, 120, 1024)])
            self.assertEqual([r["aggressor"] for r in recs[:6]],
                             ["SELL", "BUY", None, None, None, "BUY"])
            # Estrutural: 5 com 0x400 + 1 limpa interpretaveis; 3 precos nao.
            self.assertEqual(c["structural_accepted"], 6)
            self.assertEqual(c["structural_rejected"], 3)
            # Elegivel: so a linha BUY sem bit desconhecido.
            self.assertEqual(c["inference_eligible"], 1)
            self.assertEqual(c["buy_sell_conflicts"], 1)
            self.assertEqual(c["rows_with_unknown_flags"], 8)
            self.assertIn("flags_desconhecidas_nao_validadas",
                          recs[0]["eligibility_reasons"])
            self.assertIn("conflito_buy_sell_sem_lado",
                          recs[4]["eligibility_reasons"])
            self.assertIn("last_zerado_sem_flag", recs[2]["price_states"])
            self.assertEqual(c["structural_rejected_by_reason"], {
                "bid_invalido_com_flag_bid": 1,
                "negocio_sem_preco_last": 1,
                "preco_cruzado_bid_maior_ask": 1})
            self.assertFalse(out["executable"])
            json.dumps(out)  # serializavel, sem ticks alem do diagnostico

        def test_gate_original_intacto(self):
            # O parser original continua rejeitando 0x400: diagnostico
            # nao afrouxa gate nem elegibilidade.
            from qf_mt5_readonly_adapter import parse_events
            with self.assertRaises(ValueError):
                parse_events([FIXTURE_RAW[0]], symbol="WDOF27")
            ticks = parse_events([FIXTURE_RAW[5]], symbol="WDOF27")
            self.assertEqual(ticks[0].aggressor, "BUY")

        def test_numpy_e_malformado(self):
            import numpy as np
            dt = np.dtype([("time", "i8"), ("bid", "f8"), ("ask", "f8"),
                           ("last", "f8"), ("volume", "u8"),
                           ("time_msc", "i8"), ("flags", "u4"),
                           ("volume_real", "f8")])
            r = FIXTURE_RAW[0]
            arr = np.array([(r["time"], r["bid"], r["ask"], r["last"],
                             r["volume"], r["time_msc"], r["flags"],
                             r["volume_real"])], dtype=dt)
            out = diagnose_events(arr, symbol="WDOF27")
            self.assertEqual(out["records"][0]["flags_unknown"], 1024)
            bad = diagnose_events([{"flags": 1112}, 42], symbol="WDOF27")
            self.assertEqual(bad["counters"]["structural_accepted"], 0)
            self.assertEqual(bad["counters"]["inference_eligible"], 0)

        def test_no_order_surface(self):
            for name in ("order_send", "buy", "sell", "submit", "execute"):
                self.assertNotIn(name, globals())

    result = unittest.TextTestRunner(verbosity=2).run(
        unittest.defaultTestLoader.loadTestsFromTestCase(T))
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(_self_test())
