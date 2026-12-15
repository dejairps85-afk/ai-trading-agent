#!/usr/bin/env python3
"""Adaptador MT5 SOMENTE LEITURA para QuantumFlow (fail-closed).

Contrato de eventos versionado a partir de ticks MT5 (copy_ticks_*):
symbol, time_msc, bid, ask, last, volume, flags. Nenhuma superficie de
ordem (order_send/buy/sell nao existem aqui) e nenhuma reconstrucao
artificial: tick MT5 nao identifica agressor nem book, portanto OFI,
imbalance e profundidade sao SEMPRE unavailable e a decisao e ABSTAIN
para features QF016. Preco/volume agregados sao apenas diagnostico.
"""
import hashlib, json, math, re
from dataclasses import dataclass

SCHEMA_VERSION = "qf-mt5-events-v1"
ADAPTER_VERSION = "qf-mt5-readonly-v1"
_SYMBOL_RE = re.compile(r"^(WIN|WDO|IND|DOL)([A-Z]\d{2})$")
_ASSET = {"WIN": "WIN", "IND": "WIN", "WDO": "WDO", "DOL": "WDO"}
_READ_ONLY_CALLS = ("copy_ticks_from", "copy_ticks_range", "symbol_info",
                    "symbol_info_tick", "copy_rates_from")

@dataclass(frozen=True)
class MT5Tick:
    symbol: str; time_msc: int; bid: float; ask: float
    last: float; volume: float; flags: int

    @property
    def asset(self): return _ASSET[_SYMBOL_RE.match(self.symbol).group(1)]

def parse_tick(raw):
    """Dict/tupla MT5 -> MT5Tick validado; invalido levanta ValueError."""
    try:
        if isinstance(raw, dict):
            symbol, time_msc = raw["symbol"], raw["time_msc"]
            bid, ask, last = raw["bid"], raw["ask"], raw["last"]
            volume, flags = raw.get("volume", 0), raw.get("flags", 0)
        else:
            symbol, time_msc, bid, ask, last, volume, flags = raw[:7]
    except Exception as e:
        raise ValueError("tick_malformado") from e
    if not isinstance(symbol, str) or not _SYMBOL_RE.fullmatch(symbol):
        raise ValueError("simbolo_invalido")
    if type(time_msc) is not int or time_msc <= 0:
        raise ValueError("time_msc_invalido")
    for v in (bid, ask, last, volume):
        if isinstance(v, bool) or not isinstance(v, (int, float)) \
                or not math.isfinite(v):
            raise ValueError("valor_nao_finito")
    if bid <= 0 or ask < bid or last < 0 or volume < 0:
        raise ValueError("preco_volume_invalido")
    if type(flags) is not int or flags < 0:
        raise ValueError("flags_invalidas")
    return MT5Tick(symbol, time_msc, float(bid), float(ask),
                   float(last), float(volume), flags)

def parse_events(raw_events, *, expected_symbol=None):
    """Sequencia monotonica mesmo simbolo; gap/duplicata = fail-closed."""
    ticks = [parse_tick(r) for r in raw_events]
    if not ticks:
        raise ValueError("sem_eventos")
    if len({t.symbol for t in ticks}) != 1:
        raise ValueError("simbolos_misturados")
    if expected_symbol and ticks[0].symbol != expected_symbol:
        raise ValueError("simbolo_divergente")
    times = [t.time_msc for t in ticks]
    if times != sorted(times) or len(set(times)) != len(times):
        raise ValueError("sequencia_nao_monotonica_ou_duplicada")
    return tuple(ticks)

def canonical_events(ticks):
    return {"schema_version": SCHEMA_VERSION, "adapter_version": ADAPTER_VERSION,
            "symbol": ticks[0].symbol, "asset": ticks[0].asset,
            "events": [vars(t) for t in ticks]}

def events_sha256(ticks):
    blob = json.dumps(canonical_events(ticks), sort_keys=True,
                      separators=(",", ":")).encode()
    return hashlib.sha256(blob).hexdigest()

def diagnostic_features(ticks):
    """Agregados de preco/volume; agressor/book/OFI unavailable."""
    lasts = [t.last for t in ticks if t.last > 0]
    return {
        "n_events": len(ticks),
        "duration_ms": ticks[-1].time_msc - ticks[0].time_msc,
        "last_first": lasts[0] if lasts else None,
        "last_last": lasts[-1] if lasts else None,
        "volume_total": sum(t.volume for t in ticks),
        "spread_last": ticks[-1].ask - ticks[-1].bid,
        "aggressor": None, "book": None, "ofi": None,
        "imbalance": None, "large_lot": None,
        "unavailable": ("aggressor", "book", "ofi", "imbalance", "large_lot"),
    }

def decide(ticks):
    """Sem agressor/book nao ha feature QF016: ABSTAIN, ordem None."""
    return {"decision": "ABSTAIN",
            "reasons": ("mt5_sem_agressor", "mt5_sem_book_ofi"),
            "features": diagnostic_features(ticks),
            "order": None, "executable": False, "order_permission": False,
            "events_sha256": events_sha256(ticks)}

def compare_golden(ticks, golden):
    """Compara features/decisao/ordem com fixture dourada; diff explicito."""
    actual = decide(ticks)
    diffs = []
    for key in ("decision", "order", "executable", "order_permission",
                "events_sha256"):
        if actual[key] != golden.get(key):
            diffs.append(f"{key}:{golden.get(key)!r}!={actual[key]!r}")
    for k, v in golden.get("features", {}).items():
        if actual["features"].get(k) != v:
            diffs.append(f"features.{k}:{v!r}!={actual['features'].get(k)!r}")
    return {"match": not diffs, "diffs": tuple(diffs), "actual": actual}

# Fixture dourada sintetica deterministica (nao e dado de mercado).
GOLDEN_RAW = (
    {"symbol": "WINZ26", "time_msc": 1765278000000, "bid": 170000.0,
     "ask": 170005.0, "last": 170000.0, "volume": 10, "flags": 6},
    {"symbol": "WINZ26", "time_msc": 1765278000500, "bid": 170005.0,
     "ask": 170010.0, "last": 170005.0, "volume": 25, "flags": 6},
    {"symbol": "WINZ26", "time_msc": 1765278001000, "bid": 170005.0,
     "ask": 170010.0, "last": 170010.0, "volume": 5, "flags": 6},
)
def golden_fixture():
    ticks = parse_events(GOLDEN_RAW, expected_symbol="WINZ26")
    d = decide(ticks)
    return {"decision": d["decision"], "order": None, "executable": False,
            "order_permission": False, "events_sha256": d["events_sha256"],
            "features": {k: d["features"][k] for k in
                         ("n_events", "duration_ms", "volume_total",
                          "spread_last", "ofi", "imbalance")}}

def _self_test():
    import unittest
    class T(unittest.TestCase):
        def test_golden_match(self):
            ticks = parse_events(GOLDEN_RAW, expected_symbol="WINZ26")
            r = compare_golden(ticks, golden_fixture())
            self.assertTrue(r["match"], r["diffs"])
            self.assertEqual(r["actual"]["decision"], "ABSTAIN")
            self.assertIsNone(r["actual"]["order"])
        def test_no_ofi_book_artificial(self):
            f = diagnostic_features(parse_events(GOLDEN_RAW))
            self.assertIsNone(f["ofi"]); self.assertIsNone(f["book"])
            self.assertIsNone(f["imbalance"])
        def test_fail_closed(self):
            for bad in ([], [dict(GOLDEN_RAW[0], bid=float("nan"))],
                        [dict(GOLDEN_RAW[0], ask=1.0)],
                        [GOLDEN_RAW[1], GOLDEN_RAW[0]],
                        [GOLDEN_RAW[0], GOLDEN_RAW[0]],
                        [dict(GOLDEN_RAW[0], symbol="PETR4")]):
                with self.assertRaises(ValueError):
                    parse_events(bad)
        def test_golden_diff_detecta_mudanca(self):
            changed = [dict(r) for r in GOLDEN_RAW]
            changed[1]["volume"] = 26
            r = compare_golden(parse_events(changed), golden_fixture())
            self.assertFalse(r["match"])
        def test_no_order_surface(self):
            for name in ("order_send", "buy", "sell", "submit", "execute"):
                self.assertNotIn(name, globals())
    result = unittest.TextTestRunner(verbosity=2).run(
        unittest.defaultTestLoader.loadTestsFromTestCase(T))
    return 0 if result.wasSuccessful() else 1

if __name__ == "__main__":
    raise SystemExit(_self_test())
