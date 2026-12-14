#!/usr/bin/env python3
"""QF016 feature adapter: emissao causal de vetores 14/27, sem score M1.

Port para branch filha de research/qf-core-recovery (issue #3, ordem
7697292732): importa DIRETAMENTE os modulos originais do mesmo diretorio
scripts/ -- sem fallback, sem copia de formulas, sem mock em execucao
integrada. Se os originais nao estiverem importaveis, o import falha
(fail-closed) em vez de degradar silenciosamente:

  - profit_rf_confidence.base(a, side)        -> 3 features
  - profit_rf_confidence.history(bins,k,side) -> 10 features
  - profit_rf_pilot.scan(entry,day,symbol,tick,lot) -> bins 10s + precos
  - profit_rf_pilot.START/END                 -> janela 09:15-14:00 SP

Vetores (exatamente os de qf016_cost_aware_rf.examples):
  mini   x = base(mini,side) + [side] + history(mini,k,side)   -> 14
  paired y = x + base(full,side) + history(full,k,side)        -> 27

Separacao causal / label:
  - extract_features()/feature_record() NAO recebem precos nem label:
    emitem somente vetores de bins fechados <= k (bin de 10s iniciado
    em k, decisao em k+11). Candidatura espelha qf016.examples:
    v>0, |d|*5>=v (imbalance>=0,20), exit=k+21<END, full presente com
    total>0, janela nao-sobreposta reservada so pelo sinal.
  - attach_labels() e a UNICA funcao que le precos futuros (VWAP por
    segundo em entry=k+11 e exit=k+21) e reproduz o label original
    (markout bruto - fee - 2 ticks adversos). Label nunca entra no
    vetor; proveniencia do registro e revalidada antes do label.
  - Sem score M1, sem ACCEPT/REJECT economico, sem ordens: saida e
    vetor versionado + abstinencia (valid=False, motivos) quando falta
    dado. Dado malformado (contrato/sessao/grade/quantidade) e erro
    explicito (ValueError), nunca abstinencia silenciosa nem imputacao.

Validacoes fail-closed (ordem 7697292732):
  - identidade: asset WIN => mini WIN<sufixo> + full IND<mesmo sufixo>;
    asset WDO => mini WDO<sufixo> + full DOL<mesmo sufixo>; sufixo =
    codigo de vencimento B3 (mes FGHJKMNQUVXZ + ano 2 digitos), cheio
    e mini do MESMO vencimento;
  - sessao: data ISO valida YYYY-MM-DD (dia util);
  - grade: chaves de bin inteiras, multiplas de 10s, em [START, END);
  - quantidades: inteiros (sem bool/float), nao negativos, lotes
    grandes <= respectivos totais (buy_lote<=buy, sell_lote<=sell),
    inclusive nos bins de historico k-10/k-20;
  - tick canonico por asset (WIN Decimal(5), WDO Decimal("0.5")).
"""
import hashlib
import json
import math
import re
from datetime import date
from dataclasses import dataclass
from decimal import Decimal

from profit_rf_confidence import base, history
from profit_rf_pilot import END, START, scan

FEATURE_SCHEMA_VERSION = "qf016-features-v1"
ADAPTER_VERSION = "qf016-feature-adapter-v2"
POINT = {"WIN": Decimal("0.20"), "WDO": Decimal("10")}
FEE = {"WIN": Decimal("0.51"), "WDO": Decimal("2.40")}
TICK = {"WIN": Decimal(5), "WDO": Decimal("0.5")}
SLIP_TICKS = 2
_PAIR_PREFIX = {"WIN": ("WIN", "IND"), "WDO": ("WDO", "DOL")}  # (mini, full)
_CONTRACT_RE = re.compile(r"(WIN|IND|WDO|DOL)([FGHJKMNQUVXZ])(\d{2})")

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


# --- validacao de identidade / sessao / grade / quantidades ---------------

def _validate_meta(asset, session, contract_mini, contract_full):
    """Asset, par cheio/mini do mesmo vencimento e sessao valida."""
    if asset not in _PAIR_PREFIX:
        raise ValueError("asset_desconhecido")
    if not isinstance(session, str):
        raise ValueError("sessao_invalida")
    try:
        day = date.fromisoformat(session)
    except ValueError:
        raise ValueError("sessao_invalida") from None
    if day.isoformat() != session or day.weekday() >= 5:
        raise ValueError("sessao_invalida")
    mini_prefix, full_prefix = _PAIR_PREFIX[asset]
    parsed = {}
    for name, contract, prefix in (("mini", contract_mini, mini_prefix),
                                   ("full", contract_full, full_prefix)):
        if not isinstance(contract, str):
            raise ValueError(f"contrato_{name}_invalido")
        m = _CONTRACT_RE.fullmatch(contract)
        if m is None or m.group(1) != prefix:
            raise ValueError(f"contrato_{name}_invalido")
        parsed[name] = m.group(2) + m.group(3)
    if parsed["mini"] != parsed["full"]:
        raise ValueError("vencimento_cheio_mini_divergente")


def _validate_bin(k, a):
    """Bin bem-formado ou ValueError; ausencia e tratada pelo chamador."""
    if type(k) is not int or k % 10 or not START <= k < END:
        raise ValueError("bin_fora_da_grade_10s")
    if (not isinstance(a, (list, tuple)) or len(a) != 4
            or any(type(v) is not int or v < 0 for v in a)):
        raise ValueError("quantidades_invalidas")
    if a[2] > a[0] or a[3] > a[1]:
        raise ValueError("lote_grande_maior_que_total")


def _validate_bins(bins):
    if not isinstance(bins, dict):
        raise ValueError("bins_invalidos")
    for k, a in bins.items():
        _validate_bin(k, a)


def _validate_window(full, mini, k):
    """Bins usados na decisao (k, k-10, k-20); futuro nao e lido."""
    if type(k) is not int or k % 10 or not START <= k < END:
        raise ValueError("bin_fora_da_grade_10s")
    for bins in (full, mini):
        if not isinstance(bins, dict):
            raise ValueError("bins_invalidos")
        for j in (k, k - 10, k - 20):
            if j in bins:
                _validate_bin(j, bins[j])


def scan_sources(entry, day, symbol, tick, lot):
    """profit_rf_pilot.scan original, com identidade validada antes.

    lot canonico: 100 (cheio) / 250 (mini), como nas chamadas QF016.
    Sem reimplementar o parser de Trades nem degradar sem o original.
    """
    if not isinstance(symbol, str) or _CONTRACT_RE.fullmatch(symbol) is None:
        raise ValueError("contrato_invalido")
    prefix = symbol[:3]
    asset = "WIN" if prefix in ("WIN", "IND") else "WDO"
    _validate_meta(asset, day,
                   symbol if prefix in ("WIN", "WDO")
                   else _PAIR_PREFIX[asset][0] + symbol[3:],
                   symbol if prefix in ("IND", "DOL")
                   else _PAIR_PREFIX[asset][1] + symbol[3:])
    if not isinstance(tick, Decimal) or tick != TICK[asset]:
        raise ValueError("tick_invalido")
    expected_lot = 250 if prefix in ("WIN", "WDO") else 100
    if type(lot) is not int or lot != expected_lot:
        raise ValueError("lote_grande_invalido")
    if (not isinstance(entry, dict)
            or not isinstance(entry.get("path"), str)
            or not isinstance(entry.get("sha256"), str)
            or type(entry.get("rows")) is not int or entry["rows"] < 0):
        raise ValueError("entry_invalido")
    return scan(entry, day, symbol, tick, lot)


# --- registro versionado ---------------------------------------------------

@dataclass(frozen=True)
class FeatureRecord:
    schema_version: str
    asset: str
    session: str            # YYYY-MM-DD validado
    contract_mini: str
    contract_full: str
    bin_start: int          # k, segundos do dia SP, inicio do bin 10s
    decision_at: int        # k+11 (como qf016: entry)
    side: int               # +1 compra / -1 venda; 0 em abstinencia sem lado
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


def feature_record(full, mini, k, *, asset, session, contract_mini,
                   contract_full):
    """Vetor de um bin k, ou abstinencia. Sem precos, sem label, sem score.

    Dado malformado levanta ValueError; dado ausente/economicamente fora
    da candidatura vira abstinencia com motivo.
    """
    _validate_meta(asset, session, contract_mini, contract_full)
    _validate_window(full, mini, k)
    meta = dict(schema_version=FEATURE_SCHEMA_VERSION, asset=asset,
                session=session, contract_mini=contract_mini,
                contract_full=contract_full, bin_start=k, decision_at=k + 11)

    def abstain(side, *reasons):
        return FeatureRecord(side=side, valid=False, reasons=tuple(reasons),
                             mini_features=None, paired_features=None, **meta)

    a = mini.get(k)
    if a is None:
        return abstain(0, "mini_bin_ausente")
    d, v = a[0] - a[1], a[0] + a[1]
    if v <= 0:
        return abstain(0, "mini_volume_zero")
    side = 1 if d > 0 else -1
    if abs(d) * 5 < v:
        return abstain(side, "imbalance_abaixo_0_20")
    if k + 21 >= END:
        return abstain(side, "janela_sem_saida_antes_flat")
    b = full.get(k)
    if b is None or b[0] + b[1] <= 0:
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

    Todos os bins sao validados antes (grade/quantidades/historico).
    Ordem original preservada: candidatura -> missing_full -> overlap
    (janela reservada so pelo sinal) -> registro. missing_endpoint so
    existe em attach_labels(), pois depende de precos futuros.
    Retorna (records validos, coverage).
    """
    _validate_meta(asset, session, contract_mini, contract_full)
    _validate_bins(full)
    _validate_bins(mini)
    records = []
    coverage = dict(candidates=0, missing_full=0, overlap=0)
    last_exit = -1
    for k in sorted(mini):
        a = mini[k]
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
        rec = feature_record(full, mini, k, asset=asset, session=session,
                             contract_mini=contract_mini,
                             contract_full=contract_full)
        if rec.valid:
            records.append(rec)
    coverage["eligible_features"] = len(records)
    return records, coverage


def _validate_record(rec, asset, session, contract_mini, contract_full):
    """Proveniencia do registro antes de qualquer label futuro."""
    if not isinstance(rec, FeatureRecord) or rec.valid is not True:
        raise ValueError("registro_invalido")
    if (rec.schema_version != FEATURE_SCHEMA_VERSION or rec.asset != asset
            or rec.session != session
            or rec.contract_mini != contract_mini
            or rec.contract_full != contract_full):
        raise ValueError("registro_proveniencia_divergente")
    _validate_meta(rec.asset, rec.session, rec.contract_mini,
                   rec.contract_full)
    if (type(rec.bin_start) is not int or rec.bin_start % 10
            or not START <= rec.bin_start < END
            or rec.decision_at != rec.bin_start + 11
            or rec.bin_start + 21 >= END
            or type(rec.side) is not int or rec.side not in (1, -1)):
        raise ValueError("registro_proveniencia_divergente")
    for feats, n in ((rec.mini_features, 14), (rec.paired_features, 27)):
        if (not isinstance(feats, tuple) or len(feats) != n or any(
                type(v) not in (int, float) or not math.isfinite(v)
                for v in feats)):
            raise ValueError("registro_vetor_invalido")
    if rec.paired_features[:14] != rec.mini_features:
        raise ValueError("registro_vetor_inconsistente")


def attach_labels(records, prices, *, asset, session, contract_mini,
                  contract_full, tick):
    """Label futuro separado: reproduz qf016.examples (markout - custos).

    prices: {segundo: [soma_preco_ticks_x_qtd, qtd]} de scan() da MESMA
    sessao e do MESMO par cheio/mini declarados em session/contract_mini/
    contract_full (proveniencia obrigatoria dos precos). Retorna
    (rows, coverage) com rows=(mini14, paired27, label, record_id).
    Proveniencia (asset/contratos/sessao/grade/vetor) e tick canonico
    sao revalidados; registro de outra sessao/par, duplicata de
    identidade (sessao/par/bin) ou de record_id e precos malformados
    levantam ValueError; endpoint ausente apenas conta
    missing_endpoint (reserva ja feita no sinal).
    """
    _validate_meta(asset, session, contract_mini, contract_full)
    if not isinstance(tick, Decimal) or tick != TICK[asset]:
        raise ValueError("tick_invalido")
    if not isinstance(prices, dict):
        raise ValueError("precos_invalidos")
    for sec, pq in prices.items():
        if (type(sec) is not int or not START <= sec < END
                or not isinstance(pq, (list, tuple)) or len(pq) != 2
                or any(type(v) is not int for v in pq)
                or pq[0] <= 0 or pq[1] <= 0):
            raise ValueError("precos_invalidos")
    if not isinstance(records, (list, tuple)):
        raise ValueError("registros_invalidos")
    records = tuple(records)
    seen_ids, seen_identity = set(), set()
    for rec in records:
        _validate_record(rec, asset, session, contract_mini, contract_full)
        identity = (rec.asset, rec.session, rec.contract_mini,
                    rec.contract_full, rec.bin_start)
        if rec.record_id in seen_ids or identity in seen_identity:
            raise ValueError("registro_duplicado")
        seen_ids.add(rec.record_id)
        seen_identity.add(identity)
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
        gross = Decimal(rec.side) * (Decimal(r) / s - Decimal(p) / q) \
            * tick_value
        rows.append((list(rec.mini_features), list(rec.paired_features),
                     float(gross - cost), rec.record_id))
    return rows, {"missing_endpoint": missing, "eligible": len(rows)}


# --- testes de equivalencia contra o original real -------------------------

def _fixture():
    """Bins sinteticos 10s: mini/full com historico, gap e candidato."""
    k = 9 * 3600 + 20 * 60  # 09:20:00
    mini = {k - 20: [230, 170, 200, 0], k - 10: [460, 340, 250, 0],
            k: [800, 200, 500, 0], k + 10: [100, 900, 0, 600]}
    full = {k - 20: [3000, 1000, 1500, 0], k: [6000, 2000, 3000, 500],
            k + 10: [1000, 9000, 0, 5000]}  # gap full em k-10 (mascarado)
    prices = {k + 11: [34000 * 10, 10], k + 21: [34010 * 10, 10]}
    return k, full, mini, prices


def _self_test():
    import copy
    import csv
    import hashlib
    import tempfile
    import unittest
    from pathlib import Path

    # Equivalencia exige o original real; sem ele o teste falha, nao pula.
    from qf016_cost_aware_rf import examples as original_examples

    meta_win = dict(asset="WIN", session="2026-12-11",
                    contract_mini="WINZ26", contract_full="INDZ26")
    meta_wdo = dict(asset="WDO", session="2026-12-11",
                    contract_mini="WDOF27", contract_full="DOLF27")

    class T(unittest.TestCase):
        def _equivalence(self, meta, tick):
            k, full, mini, prices = _fixture()
            recs, cov = extract_features(full, mini, **meta)
            rows, lcov = attach_labels(recs, prices, tick=tick, **meta)
            ref, rcov = original_examples(full, mini, prices,
                                          meta["asset"], tick)
            self.assertEqual(len(recs), 1)
            self.assertEqual(len(recs[0].mini_features), 14)
            self.assertEqual(len(recs[0].paired_features), 27)
            self.assertEqual(rows[0][0], ref[0][0])   # igualdade exata x
            self.assertEqual(rows[0][1], ref[0][1])   # igualdade exata y
            self.assertEqual(rows[0][2], ref[0][2])   # label identico
            for key in ("candidates", "missing_full", "overlap"):
                self.assertEqual(cov[key], rcov[key], key)
            self.assertEqual(lcov["missing_endpoint"],
                             rcov["missing_endpoint"])
            self.assertEqual(lcov["eligible"], rcov["eligible"])
            idx = PAIRED_FEATURE_NAMES.index("full_hist_present_1")
            self.assertEqual(recs[0].paired_features[idx], 0.0)  # gap

        def test_equivalencia_win(self):
            self._equivalence(meta_win, Decimal(5))

        def test_equivalencia_wdo(self):
            self._equivalence(meta_wdo, Decimal("0.5"))

        def test_sem_precos_sem_label_sem_score(self):
            k, full, mini, _ = _fixture()
            rec = feature_record(full, mini, k, **meta_win)
            self.assertTrue(rec.valid)
            for forbidden in ("label", "score", "price", "pnl"):
                self.assertNotIn(forbidden, rec.canonical())

        def test_invariancia_ao_futuro(self):
            k, full, mini, _ = _fixture()
            before = feature_record(full, mini, k, **meta_win)
            mini2, full2 = dict(mini), dict(full)
            mini2[k + 10] = [10**9, 0, 10**9, 0]
            full2[k + 10] = [0, 10**9, 0, 10**9]
            mini2[k + 1000] = [10**9, 0, 0, 0]
            after = feature_record(full2, mini2, k, **meta_win)
            self.assertEqual(before, after)
            self.assertEqual(before.record_id, after.record_id)

        def test_abstinencias_e_overlap_missing(self):
            k, full, mini, prices = _fixture()
            low = dict(mini); low[k] = [510, 490, 0, 0]
            self.assertEqual(feature_record(full, low, k, **meta_win).reasons,
                             ("imbalance_abaixo_0_20",))
            self.assertEqual(feature_record({}, mini, k, **meta_win).reasons,
                             ("full_ausente_ou_vazio",))
            mini[k + 10] = [900, 100, 0, 0]     # candidato sobreposto
            full[k + 10] = [9000, 1000, 0, 0]
            mini[k + 100] = [900, 100, 0, 0]    # sem full
            recs, cov = extract_features(full, mini, **meta_win)
            _, rcov = original_examples(full, mini, prices, "WIN",
                                        Decimal(5))
            for key in ("candidates", "missing_full", "overlap"):
                self.assertEqual(cov[key], rcov[key], key)
            self.assertEqual(len(recs), rcov["eligible"])

        def test_missing_endpoint_reserva_nao_muda(self):
            k, full, mini, _ = _fixture()
            mini[k + 30] = [900, 100, 0, 0]     # apos a janela reservada
            full[k + 30] = [9000, 1000, 0, 0]
            prices = {k + 41: [34000 * 10, 10], k + 51: [33990 * 10, 10]}
            recs, _ = extract_features(full, mini, **meta_win)
            rows, lcov = attach_labels(recs, prices, tick=Decimal(5),
                                       **meta_win)
            ref, rcov = original_examples(full, mini, prices, "WIN",
                                          Decimal(5))
            self.assertEqual(lcov["missing_endpoint"], 1)
            self.assertEqual(lcov["missing_endpoint"],
                             rcov["missing_endpoint"])
            self.assertEqual([r[:3] for r in rows], ref)

        def test_validacoes_identidade_sessao_grade_quantidades(self):
            k, full, mini, _ = _fixture()
            bad_meta = [
                dict(meta_win, contract_full="INDX26"),   # vencimento dif.
                dict(meta_win, contract_mini="WDOF27"),   # par trocado
                dict(meta_wdo, contract_full="INDZ26"),   # full errado
                dict(meta_win, asset="WDO"),              # asset x contratos
                dict(meta_win, session="2026-12-12"),     # sabado
                dict(meta_win, session="11/12/2026"),     # formato
                dict(meta_win, contract_mini="WIN"),      # sem vencimento
            ]
            for meta in bad_meta:
                with self.assertRaises(ValueError, msg=str(meta)):
                    feature_record(full, mini, k, **meta)
            # fullmatch: sufixo/quebra de linha nao escapam do contrato
            for contract in ("WINZ26\n", "WINZ26X", " WINZ26", "WINZ266"):
                with self.assertRaises(ValueError, msg=repr(contract)):
                    feature_record(full, mini, k,
                                   **dict(meta_win, contract_mini=contract))
                with self.assertRaises(ValueError, msg=repr(contract)):
                    scan_sources({"path": "x", "sha256": "y", "rows": 0},
                                 "2026-12-11", contract, Decimal(5), 250)
            with self.assertRaises(ValueError):           # fora da grade
                feature_record(full, mini, k + 5, **meta_win)
            for mutate in (
                    lambda m: m.__setitem__(k, [800.0, 200, 0, 0]),  # float
                    lambda m: m.__setitem__(k, [800, -1, 0, 0]),     # negat.
                    lambda m: m.__setitem__(k, [800, 200, 801, 0]),  # lote>
                    lambda m: m.__setitem__(k - 10, [460, 340, 0, 341]),
                    lambda m: m.__setitem__(k + 5, [1, 1, 0, 0])):   # grade
                bad = copy.deepcopy(mini); mutate(bad)
                with self.assertRaises(ValueError):
                    extract_features(full, bad, **meta_win)
            bad_full = copy.deepcopy(full)
            bad_full[k - 20] = [3000, 1000, 3001, 0]      # historico full
            with self.assertRaises(ValueError):
                feature_record(bad_full, mini, k, **meta_win)

        def test_attach_labels_proveniencia_e_tick(self):
            k, full, mini, prices = _fixture()
            recs, _ = extract_features(full, mini, **meta_win)
            with self.assertRaises(ValueError):           # tick errado
                attach_labels(recs, prices, tick=Decimal("0.5"), **meta_win)
            with self.assertRaises(ValueError):           # asset divergente
                attach_labels(recs, prices, tick=Decimal("0.5"), **meta_wdo)
            with self.assertRaises(ValueError):           # duplicado
                attach_labels(recs * 2, prices, tick=Decimal(5), **meta_win)
            with self.assertRaises(ValueError):           # preco malformado
                attach_labels(recs, {k + 11: [0, 10]}, tick=Decimal(5),
                              **meta_win)
            # proveniencia dos precos: outra sessao ou outro par nao casa
            with self.assertRaises(ValueError):
                attach_labels(recs, prices, tick=Decimal(5),
                              **dict(meta_win, session="2026-12-10"))
            with self.assertRaises(ValueError):
                attach_labels(recs, prices, tick=Decimal(5),
                              **dict(meta_win, contract_mini="WINX26",
                                     contract_full="INDX26"))
            # registro de outra sessao misturado ao lote
            other, _ = extract_features(
                full, mini, **dict(meta_win, session="2026-12-10"))
            with self.assertRaises(ValueError):
                attach_labels(recs + other, prices, tick=Decimal(5),
                              **meta_win)
            # duplicata de identidade com vetor alterado (record_id difere)
            from dataclasses import replace
            altered = replace(
                recs[0],
                mini_features=(recs[0].mini_features[0] + 1.0,)
                + recs[0].mini_features[1:],
                paired_features=(recs[0].paired_features[0] + 1.0,)
                + recs[0].paired_features[1:])
            self.assertNotEqual(altered.record_id, recs[0].record_id)
            with self.assertRaises(ValueError):
                attach_labels([recs[0], altered], prices, tick=Decimal(5),
                              **meta_win)
            # side bool nao e side inteiro (True == 1 nao passa)
            with self.assertRaises(ValueError):
                attach_labels([replace(recs[0], side=True)], prices,
                              tick=Decimal(5), **meta_win)
            with self.assertRaises(ValueError):
                attach_labels([replace(recs[0], valid=1)], prices,
                              tick=Decimal(5), **meta_win)

        def test_scan_original_real(self):
            rows = [["WINZ26", "12/11/2026", "09:20:05", "B1", "170000",
                     "300", "S1", "Buyer"],
                    ["WINZ26", "12/11/2026", "09:20:01", "B2", "169995",
                     "100", "S2", "Seller"]]
            with tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp) / "trades.csv"
                with path.open("w", encoding="cp1252", newline="") as f:
                    csv.writer(f, delimiter=";").writerows(rows)
                entry = {"path": str(path), "rows": 2,
                         "sha256": hashlib.sha256(
                             path.read_bytes()).hexdigest()}
                bins, prices, counts = scan_sources(
                    entry, "2026-12-11", "WINZ26", Decimal(5), 250)
                k = 9 * 3600 + 20 * 60
                self.assertEqual(bins[k], [300, 100, 300, 0])
                self.assertEqual(counts["Buyer"], 1)
                with self.assertRaises(ValueError):       # lote errado
                    scan_sources(entry, "2026-12-11", "WINZ26",
                                 Decimal(5), 100)

    suite = unittest.TestLoader().loadTestsFromTestCase(T)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(_self_test())
