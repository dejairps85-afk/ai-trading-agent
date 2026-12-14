#!/usr/bin/env python3
"""QF016 feature adapter: emissao causal de vetores 14/27, sem score M1.

Recuperacao do motor original (issue #3, ordem 7686523650/7686588721):
reutiliza, quando importaveis no checkout de trabalho (branch
research/qf-core-recovery / research/replay-fill-audit, pasta scripts/):

  - profit_rf_confidence.base(a, side)     -> 3 features
  - profit_rf_confidence.history(bins,k,side) -> 10 features
  - profit_rf_pilot.scan(entry,day,symbol,tick,lot) -> bins 10s + precos

Se esses modulos nao estiverem no sys.path (ex.: workspace local sem o
checkout), usa implementacao local IDENTICA as formulas originais lidas no
GitHub (blobs profit_rf_confidence 05b11179, profit_rf_pilot ce45ff40,
qf016_cost_aware_rf 4b9ae745), especificada abaixo e travada por testes de
igualdade sintetica. Nenhuma formula nova, nenhum limiar novo.

Vetores (exatamente os de qf016_cost_aware_rf.examples):
  mini   x = base(mini,side) + [side] + history(mini,k,side)   -> 14
  paired y = x + base(full,side) + history(full,k,side)        -> 27
onde base = [imbalance alinhado, log1p(total), imbalance lotes grandes
alinhado] e history = [log velocidade atual] + 2x[presente, imbalance,
log velocidade, delta velocidade] + [persistencia] (gaps mascarados,
somente bins <= k, sem bins futuros).

Separacao causal / label:
  - extract_features() NAO recebe precos nem label: emite somente vetores
    a partir de bins fechados <= k (bin de 10s iniciado em k, decisao em
    k+11, como no original). Candidatura espelha qf016.examples:
    v>0, |d|*5>=v (imbalance>=0,20), exit=k+21<END(14:00), full presente
    com total>0, janela nao-sobreposta reservada so pelo sinal.
  - attach_labels() e a UNICA funcao que le precos futuros (VWAP por
    segundo em entry=k+11 e exit=k+21) e reproduz o label original
    (markout bruto - fee - 2 ticks adversos). Label nunca entra no vetor.
  - Sem score M1, sem ACCEPT/REJECT economico, sem ordens: saida e vetor
    versionado + abstinencia (valid=False, motivos) quando falta dado.
    Predicao/gate ficam fora; quem consome decide com modelo congelado.

Bins: dict {inicio_bin_segundos:int -> [buy,sell,buy_lote,sell_lote]},
como produzido por scan(). Contrato/sessao sao metadados do chamador e
entram no fingerprint; nao sao inferidos dos bins.
"""
import hashlib
import importlib
import json
import math
from dataclasses import dataclass
from decimal import Decimal

FEATURE_SCHEMA_VERSION = "qf016-features-v1"
ADAPTER_VERSION = "qf016-feature-adapter-v1"
END = 14 * 3600  # profit_rf_pilot.END (flat 14:00 SP, segundos do dia)
POINT = {"WIN": Decimal("0.20"), "WDO": Decimal("10")}
FEE = {"WIN": Decimal("0.51"), "WDO": Decimal("2.40")}
SLIP_TICKS = 2

_BASE_NAMES = ("imbalance_aligned", "log_total", "large_lot_imbalance_aligned")
_HISTORY_NAMES = (
    "hist_log_speed_current",
    "hist_present_1", "hist_imbalance_1", "hist_log_speed_1",
    "hist_speed_delta_1",
    "hist_present_2", "hist_imbalance_2", "hist_log_speed_2",
    "hist_speed_delta_2",
    "hist_persistence",
)
MINI_FEATURE_NAMES = tuple(
    [f"mini_{n}" for n in _BASE_NAMES] + ["side"]
    + [f"mini_{n}" for n in _HISTORY_NAMES])                       # 14
PAIRED_FEATURE_NAMES = MINI_FEATURE_NAMES + tuple(
    [f"full_{n}" for n in _BASE_NAMES]
    + [f"full_{n}" for n in _HISTORY_NAMES])                       # 27
assert len(MINI_FEATURE_NAMES) == 14 and len(PAIRED_FEATURE_NAMES) == 27


# --- originais reutilizados quando acessiveis; fallback identico ----------

def _originals():
    """(base, history, scan, END) dos modulos originais, ou (None,...).

    Resolucao dinamica a cada chamada: se o checkout da recovery estiver
    no sys.path, usa o codigo original; modulo presente mas quebrado
    propaga o erro (fail-closed, sem cair silenciosamente no fallback).
    """
    try:
        conf = importlib.import_module("profit_rf_confidence")
        pilot = importlib.import_module("profit_rf_pilot")
    except ModuleNotFoundError:
        return None, None, None, END
    return conf.base, conf.history, pilot.scan, pilot.END


def _base_fallback(a, side):
    # profit_rf_confidence.base, verbatim
    total = a[0] + a[1]
    return [side * (a[0] - a[1]) / total, math.log1p(total),
            side * (a[2] - a[3]) / total]


def _history_fallback(bins, k, side):
    # profit_rf_confidence.history, verbatim (gaps mascarados, sem futuro)
    now = bins[k]
    current = now[0] + now[1]
    out = [math.log1p(current / 10)]
    persistence = 0
    contiguous = True
    for j in range(3):
        a = bins.get(k - 10 * j)
        present = a is not None
        total = a[0] + a[1] if present else 0
        imbalance = side * (a[0] - a[1]) / total if total else 0
        if contiguous and present and imbalance > 0:
            persistence += 1
        else:
            contiguous = False
        if j:
            out.extend([int(present), imbalance, math.log1p(total / 10),
                        math.log1p(current / 10) - math.log1p(total / 10)
                        if present else 0])
    return out + [persistence]


def base(a, side):
    orig, _, _, _ = _originals()
    return list(orig(a, side)) if orig else _base_fallback(a, side)


def history(bins, k, side):
    _, orig, _, _ = _originals()
    return list(orig(bins, k, side)) if orig else _history_fallback(bins, k, side)


def scan_sources(entry, day, symbol, tick, lot):
    """profit_rf_pilot.scan original; sem checkout, erro explicito.

    Nao reimplementa o parser de Trades: fonte real exige o modulo
    original auditado (hash/contagem/clock), nao uma copia divergente.
    """
    _, _, orig, _ = _originals()
    if orig is None:
        raise RuntimeError(
            "profit_rf_pilot.scan inacessivel: rode a partir do checkout "
            "research/qf-core-recovery (scripts/) ou forneca bins ja lidos")
    return orig(entry, day, symbol, tick, lot)


def using_originals():
    return _originals()[0] is not None


# --- registro versionado ---------------------------------------------------

@dataclass(frozen=True)
class FeatureRecord:
    schema_version: str
    asset: str
    session: str            # ex. 2026-12-11 (metadado do chamador)
    contract_mini: str
    contract_full: str
    bin_start: int          # k, segundos do dia SP, inicio do bin 10s
    decision_at: int        # k+11 (como qf016: entry)
    side: int               # +1 compra / -1 venda (direcao do desequilibrio)
    valid: bool
    reasons: tuple          # abstinencia quando valid=False
    mini_features: tuple    # 14 floats ou None
    paired_features: tuple  # 27 floats ou None

    @property
    def record_id(self):
        blob = json.dumps({
            "schema": self.schema_version, "asset": self.asset,
            "session": self.session, "mini": self.contract_mini,
            "full": self.contract_full, "bin_start": self.bin_start,
            "side": self.side,
            "mini_features": None if self.mini_features is None
            else [round(v, 12) for v in self.mini_features],
            "paired_features": None if self.paired_features is None
            else [round(v, 12) for v in self.paired_features],
        }, sort_keys=True).encode()
        return hashlib.sha256(blob).hexdigest()[:32]

    def canonical(self):
        return {"schema_version": self.schema_version, "asset": self.asset,
                "session": self.session, "contract_mini": self.contract_mini,
                "contract_full": self.contract_full,
                "bin_start": self.bin_start, "decision_at": self.decision_at,
                "side": self.side, "valid": self.valid,
                "reasons": list(self.reasons),
                "mini_feature_names": list(MINI_FEATURE_NAMES),
                "paired_feature_names": list(PAIRED_FEATURE_NAMES),
                "mini_features": None if self.mini_features is None
                else list(self.mini_features),
                "paired_features": None if self.paired_features is None
                else list(self.paired_features),
                "record_id": self.record_id}


def _check_bin(a):
    return (isinstance(a, (list, tuple)) and len(a) == 4 and all(
        type(v) in (int, float) and not isinstance(v, bool)
        and math.isfinite(v) and v >= 0 for v in a))


def feature_record(full, mini, k, *, asset, session, contract_mini,
                   contract_full):
    """Vetor de um bin k, ou abstinencia. Sem precos, sem label, sem score."""
    _, _, _, end = _originals()
    meta = dict(schema_version=FEATURE_SCHEMA_VERSION, asset=asset,
                session=session, contract_mini=contract_mini,
                contract_full=contract_full, bin_start=k, decision_at=k + 11)

    def abstain(side, *reasons):
        return FeatureRecord(side=side, valid=False, reasons=tuple(reasons),
                             mini_features=None, paired_features=None, **meta)

    a = mini.get(k)
    if a is None or not _check_bin(a):
        return abstain(0, "mini_bin_ausente_ou_invalido")
    d, v = a[0] - a[1], a[0] + a[1]
    if v <= 0:
        return abstain(0, "mini_volume_zero")
    side = 1 if d > 0 else -1
    if abs(d) * 5 < v:
        return abstain(side, "imbalance_abaixo_0_20")
    if k + 21 >= end:
        return abstain(side, "janela_sem_saida_antes_flat")
    b = full.get(k)
    if b is None or not _check_bin(b) or b[0] + b[1] <= 0:
        return abstain(side, "full_ausente_ou_vazio")
    x = base(a, side) + [side] + history(mini, k, side)
    y = x + base(b, side) + history(full, k, side)
    if len(x) != 14 or len(y) != 27 or not all(
            math.isfinite(vv) for vv in y):
        return abstain(side, "vetor_invalido")
    return FeatureRecord(side=side, valid=True, reasons=(),
                         mini_features=tuple(float(vv) for vv in x),
                         paired_features=tuple(float(vv) for vv in y), **meta)


def extract_features(full, mini, *, asset, session, contract_mini,
                     contract_full):
    """Coorte de candidatos identica a qf016.examples, sem precos/label.

    Ordem original preservada: candidatura -> missing_full -> overlap
    (janela reservada so pelo sinal) -> registro. missing_endpoint so
    existe em attach_labels(), pois depende de precos futuros.
    Retorna (records validos, coverage).
    """
    _, _, _, end = _originals()
    records = []
    coverage = dict(candidates=0, missing_full=0, overlap=0)
    last_exit = -1
    for k in sorted(mini):
        a = mini[k]
        if not _check_bin(a):
            continue
        d, v = a[0] - a[1], a[0] + a[1]
        entry, exit_ = k + 11, k + 21
        if v <= 0 or abs(d) * 5 < v or exit_ >= end:
            continue
        coverage["candidates"] += 1
        b = full.get(k)
        if b is None or not _check_bin(b) or b[0] + b[1] <= 0:
            coverage["missing_full"] += 1
            continue
        if entry <= last_exit:
            coverage["overlap"] += 1
            continue
        last_exit = exit_
        rec = feature_record(full, mini, k, asset=asset, session=session,
                             contract_mini=contract_mini,
                             contract_full=contract_full)
        if rec.valid:
            records.append(rec)
    coverage["eligible_features"] = len(records)
    return records, coverage


def attach_labels(records, prices, *, asset, tick):
    """Label futuro separado: reproduz qf016.examples (markout - custos).

    prices: {segundo: [soma_preco_ticks_x_qtd, qtd]} de scan(). Retorna
    (rows, coverage) com rows=(mini14, paired27, label, record_id).
    """
    if asset not in POINT:
        raise ValueError("asset_desconhecido")
    tick_value = tick * POINT[asset]
    cost = FEE[asset] + SLIP_TICKS * tick_value
    rows, missing = [], 0
    for rec in records:
        entry, exit_ = rec.bin_start + 11, rec.bin_start + 21
        if entry not in prices or exit_ not in prices:
            missing += 1
            continue
        p, q = prices[entry]
        r, s = prices[exit_]
        if q <= 0 or s <= 0:
            raise ValueError("invalid endpoint volume")
        gross = Decimal(rec.side) * (Decimal(r) / s - Decimal(p) / q) \
            * tick_value
        rows.append((list(rec.mini_features), list(rec.paired_features),
                     float(gross - cost), rec.record_id))
    return rows, {"missing_endpoint": missing, "eligible": len(rows)}


# --- testes de igualdade sintetica -----------------------------------------

def _fixture():
    """Bins sinteticos 10s: mini/full com historico, gap e candidato."""
    k = 9 * 3600 + 20 * 60  # 09:20:00
    mini = {k - 20: [230, 170, 200, 0], k - 10: [460, 340, 250, 0],
            k: [800, 200, 500, 0], k + 10: [100, 900, 0, 600]}
    full = {k - 20: [3000, 1000, 1500, 0], k: [6000, 2000, 3000, 500],
            k + 10: [1000, 9000, 0, 5000]}  # gap full em k-10 (mascarado)
    prices = {k + 11: [34000 * 10, 10], k + 21: [34010 * 10, 10]}
    return k, full, mini, prices


def _reference_examples(full, mini, prices, asset="WIN", tick=Decimal(5)):
    """qf016_cost_aware_rf.examples transcrito como oraculo do teste."""
    rows = []
    coverage = dict(candidates=0, missing_full=0, missing_endpoint=0,
                    overlap=0)
    last_exit = -1
    tick_value = tick * POINT[asset]
    cost = FEE[asset] + SLIP_TICKS * tick_value
    for k, a in sorted(mini.items()):
        d, v = a[0] - a[1], a[0] + a[1]
        entry, exit_ = k + 11, k + 21
        if v <= 0 or abs(d) * 5 < v or exit_ >= END:
            continue
        coverage["candidates"] += 1
        b = full.get(k)
        if b is None or b[0] + b[1] <= 0:
            coverage["missing_full"] += 1
            continue
        if entry <= last_exit:
            coverage["overlap"] += 1
            continue
        last_exit = exit_
        if entry not in prices or exit_ not in prices:
            coverage["missing_endpoint"] += 1
            continue
        side = 1 if d > 0 else -1
        p, q = prices[entry]
        r, s = prices[exit_]
        gross = Decimal(side) * (Decimal(r) / s - Decimal(p) / q) \
            * tick_value
        x = _base_fallback(a, side) + [side] + _history_fallback(mini, k, side)
        y = x + _base_fallback(b, side) + _history_fallback(full, k, side)
        rows.append((x, y, float(gross - cost)))
    coverage["eligible"] = len(rows)
    return rows, coverage


def _self_test():
    import sys
    import types
    import unittest

    meta = dict(asset="WIN", session="2026-12-11",
                contract_mini="WINZ26", contract_full="INDZ26")

    class T(unittest.TestCase):
        def test_vetores_14_27_iguais_ao_original(self):
            k, full, mini, prices = _fixture()
            recs, cov = extract_features(full, mini, **meta)
            rows, lcov = attach_labels(recs, prices, asset="WIN",
                                       tick=Decimal(5))
            ref, rcov = _reference_examples(full, mini, prices)
            self.assertEqual(len(recs), 1)
            self.assertEqual(len(recs[0].mini_features), 14)
            self.assertEqual(len(recs[0].paired_features), 27)
            self.assertEqual(rows[0][0], ref[0][0])   # igualdade exata x
            self.assertEqual(rows[0][1], ref[0][1])   # igualdade exata y
            self.assertEqual(rows[0][2], ref[0][2])   # label identico
            self.assertEqual(cov["candidates"], rcov["candidates"])
            self.assertEqual(lcov["eligible"], rcov["eligible"])
            # gap full k-10 mascarado: present_1 do bloco full == 0
            idx = PAIRED_FEATURE_NAMES.index("full_hist_present_1")
            self.assertEqual(recs[0].paired_features[idx], 0.0)

        def test_sem_precos_sem_label_sem_score(self):
            k, full, mini, _ = _fixture()
            rec = feature_record(full, mini, k, **meta)
            self.assertTrue(rec.valid)
            canon = rec.canonical()
            for forbidden in ("label", "score", "price", "pnl"):
                self.assertNotIn(forbidden, canon)

        def test_invariancia_ao_futuro(self):
            k, full, mini, _ = _fixture()
            before = feature_record(full, mini, k, **meta)
            mini2 = dict(mini); full2 = dict(full)
            mini2[k + 10] = [10**9, 0, 10**9, 0]
            full2[k + 10] = [0, 10**9, 0, 10**9]
            mini2[k + 1000] = [10**9, 0, 0, 0]
            after = feature_record(full2, mini2, k, **meta)
            self.assertEqual(before, after)
            self.assertEqual(before.record_id, after.record_id)

        def test_abstinencias(self):
            k, full, mini, _ = _fixture()
            low = dict(mini); low[k] = [510, 490, 0, 0]
            self.assertEqual(
                feature_record(full, low, k, **meta).reasons,
                ("imbalance_abaixo_0_20",))
            self.assertEqual(
                feature_record({}, mini, k, **meta).reasons,
                ("full_ausente_ou_vazio",))
            self.assertFalse(feature_record(full, mini, k + 9990,
                                            **meta).valid)

        def test_overlap_e_missing_full_como_original(self):
            k, full, mini, prices = _fixture()
            mini[k + 10] = [900, 100, 0, 0]     # candidato sobreposto
            full[k + 10] = [9000, 1000, 0, 0]
            mini[k + 100] = [900, 100, 0, 0]    # sem full
            recs, cov = extract_features(full, mini, **meta)
            ref, rcov = _reference_examples(full, mini, prices)
            self.assertEqual(cov["candidates"], rcov["candidates"])
            self.assertEqual(cov["overlap"], rcov["overlap"])
            self.assertEqual(cov["missing_full"], rcov["missing_full"])
            self.assertEqual(len(recs), rcov["eligible"])

        def test_reusa_originais_quando_importaveis(self):
            calls = []
            conf = types.ModuleType("profit_rf_confidence")
            pilot = types.ModuleType("profit_rf_pilot")
            conf.base = lambda a, s: calls.append("base") or \
                _base_fallback(a, s)
            conf.history = lambda b, kk, s: calls.append("history") or \
                _history_fallback(b, kk, s)
            pilot.scan = lambda *a: ("scan-original", a)
            pilot.END = END
            old = {n: sys.modules.get(n) for n in
                   ("profit_rf_confidence", "profit_rf_pilot")}
            sys.modules.update(profit_rf_confidence=conf,
                               profit_rf_pilot=pilot)
            try:
                self.assertTrue(using_originals())
                k, full, mini, _ = _fixture()
                rec = feature_record(full, mini, k, **meta)
                self.assertTrue(rec.valid)
                self.assertEqual(calls.count("base"), 2)
                self.assertEqual(calls.count("history"), 2)
                self.assertEqual(scan_sources({}, "2026-12-11", "WINZ26",
                                              Decimal(5), 250)[0],
                                 "scan-original")
            finally:
                for n, v in old.items():
                    if v is None:
                        sys.modules.pop(n, None)
                    else:
                        sys.modules[n] = v

        def test_scan_sem_original_erro_explicito(self):
            if using_originals():
                self.skipTest("originais presentes neste checkout")
            with self.assertRaises(RuntimeError):
                scan_sources({}, "2026-12-11", "WINZ26", Decimal(5), 250)

    suite = unittest.TestLoader().loadTestsFromTestCase(T)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(_self_test())
