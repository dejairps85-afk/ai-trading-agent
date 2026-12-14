#!/usr/bin/env python3
"""QuantumFlow adaptador causal de features (prototipo, simulacao apenas).

Vetor de features versionado a partir de eventos fechados <= T, decisao
ACCEPT/REJECT/ABSTAIN e interface com o paper gate existente
(qf_paper_gate.TradePlan/PaperGate). Sem ordens reais, sem novo modelo:
score congelado pre-registrado, apenas para validar a integracao causal
(evento -> vetor -> abstinencia -> plano -> gate) antes de ligar qualquer
modelo recuperado (QF016B/RF/ensemble).

Causalidade: decide() le somente events[:idx+1]; mutar ou anexar eventos
futuros nao muda decisao, vetor nem data_hash (testado). Book/OFI so entram
se book_verified=True; sem verificacao, feature fica None e, se exigida
pela config, a decisao e ABSTAIN (fail-closed, nunca reconstruir de volume).
"""
import hashlib
import json
import math
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from qf_paper_gate import PaperGate, Policy, TradePlan

SP_TZ = ZoneInfo("America/Sao_Paulo")
FEATURE_VERSION = "qf-causal-features-v1"
ADAPTER_VERSION = "qf-causal-adapter-v1"
COST_BRL = {"WIN": Decimal("0.51"), "WDO": Decimal("2.40")}


@dataclass(frozen=True)
class Event:
    """Barra M1 fechada. Precos em ticks inteiros positivos."""
    at: datetime            # abertura da barra, aware America/Sao_Paulo
    asset: str              # WIN | WDO
    contract: str           # ex. WINZ26
    open_ticks: int
    high_ticks: int
    low_ticks: int
    close_ticks: int
    agg_buy: float = None   # agressao nativa contratos/barra fechada
    agg_sell: float = None
    ofi_normalized: float = None
    book_verified: bool = False
    aggressor_verified: bool = False

    def validate(self):
        errs = []
        if not isinstance(self.at, datetime) or self.at.tzinfo is None:
            errs.append("timestamp_sem_fuso")
        elif self.at.utcoffset() != self.at.astimezone(SP_TZ).utcoffset() or \
                self.at.replace(tzinfo=None) != self.at.astimezone(SP_TZ).replace(tzinfo=None):
            errs.append("timestamp_fora_sao_paulo")
        if isinstance(self.at, datetime) and (self.at.second or self.at.microsecond):
            errs.append("timestamp_fora_minuto")
        for n in ("open_ticks", "high_ticks", "low_ticks", "close_ticks"):
            v = getattr(self, n)
            if type(v) is not int or v <= 0:
                errs.append(f"{n}_invalido")
        if not errs and not (self.low_ticks <= min(self.open_ticks, self.close_ticks)
                             <= max(self.open_ticks, self.close_ticks) <= self.high_ticks):
            errs.append("ohlc_inconsistente")
        for n in ("agg_buy", "agg_sell", "ofi_normalized"):
            v = getattr(self, n)
            if v is not None and (isinstance(v, bool) or not isinstance(v, (int, float))
                                  or not math.isfinite(v)):
                errs.append(f"{n}_nao_finito")
        if self.agg_buy is not None and self.agg_buy < 0:
            errs.append("agg_buy_negativo")
        if self.agg_sell is not None and self.agg_sell < 0:
            errs.append("agg_sell_negativo")
        if self.ofi_normalized is not None and not (-1.0 <= self.ofi_normalized <= 1.0):
            errs.append("ofi_fora_dominio")
        return errs


@dataclass(frozen=True)
class AdapterConfig:
    version: str = ADAPTER_VERSION
    feature_version: str = FEATURE_VERSION
    lookback: int = 3
    score_threshold: float = 0.20
    imbalance_min: float = 0.10
    require_book: bool = False
    weights: tuple = (0.45, 0.25, 0.20, 0.10)  # imb, resposta, continuidade, desloc.

    def validate(self):
        errs = []
        if self.feature_version != FEATURE_VERSION:
            errs.append("feature_version_desconhecida")
        if type(self.lookback) is not int or self.lookback < 1:
            errs.append("lookback_invalido")
        if len(self.weights) != 4 or any(not math.isfinite(w) or w < 0 or w > 1
                                         for w in self.weights) \
                or abs(sum(self.weights) - 1.0) > 1e-9:
            errs.append("pesos_invalidos")
        for n in ("score_threshold", "imbalance_min"):
            v = getattr(self, n)
            if not math.isfinite(v) or not (-1.0 <= v <= 1.0):
                errs.append(f"{n}_fora_dominio")
        return errs

    def fingerprint(self):
        blob = json.dumps({
            "version": self.version, "feature_version": self.feature_version,
            "lookback": self.lookback, "score_threshold": self.score_threshold,
            "imbalance_min": self.imbalance_min, "require_book": self.require_book,
            "weights": list(self.weights)}, sort_keys=True).encode()
        return hashlib.sha256(blob).hexdigest()


@dataclass(frozen=True)
class FeatureVector:
    version: str
    at: datetime
    asset: str
    contract: str
    side: int
    imbalance_aligned: float
    price_response_efficiency: float
    continuity: float
    displacement_ticks: int
    ofi_aligned: float  # None se book nao verificado/ausente

    def canonical(self):
        return {"version": self.version, "at": self.at.isoformat(),
                "asset": self.asset, "contract": self.contract, "side": self.side,
                "imbalance_aligned": round(self.imbalance_aligned, 12),
                "price_response_efficiency": round(self.price_response_efficiency, 12),
                "continuity": round(self.continuity, 12),
                "displacement_ticks": self.displacement_ticks,
                "ofi_aligned": None if self.ofi_aligned is None
                else round(self.ofi_aligned, 12)}

    def fingerprint(self):
        return hashlib.sha256(json.dumps(
            self.canonical(), sort_keys=True).encode()).hexdigest()


@dataclass(frozen=True)
class Decision:
    status: str          # ACCEPT | REJECT | ABSTAIN
    reasons: tuple
    side: int
    score: float         # None em ABSTAIN
    features: object     # FeatureVector | None
    data_hash: str       # hash somente dos eventos <= T
    data_timestamp: datetime
    config_fingerprint: str

    @property
    def decision_id(self):
        return hashlib.sha256(json.dumps({
            "status": self.status, "side": self.side,
            "data_hash": self.data_hash,
            "config": self.config_fingerprint,
            "features": None if self.features is None
            else self.features.fingerprint()},
            sort_keys=True).encode()).hexdigest()[:32]


def _imbalance(ev):
    if ev.agg_buy is None or ev.agg_sell is None:
        return None
    total = ev.agg_buy + ev.agg_sell
    if total <= 0:
        return None
    return (ev.agg_buy - ev.agg_sell) / total


def _data_hash(events):
    rows = [{"at": e.at.isoformat(), "asset": e.asset, "contract": e.contract,
             "o": e.open_ticks, "h": e.high_ticks, "l": e.low_ticks,
             "c": e.close_ticks, "agg_buy": e.agg_buy, "agg_sell": e.agg_sell,
             "ofi": e.ofi_normalized if e.book_verified else None}
            for e in events]
    return hashlib.sha256(json.dumps(rows, sort_keys=True).encode()).hexdigest()


class CausalAdapter:
    def __init__(self, config=None):
        self.config = config or AdapterConfig()
        errs = self.config.validate()
        if errs:
            raise ValueError(",".join(errs))

    def decide(self, events, idx, side):
        """Decisao no fechamento da barra idx. Le so events[:idx+1]."""
        if type(side) is not int or side not in (1, -1):
            raise ValueError("lado_invalido")
        if not (0 <= idx < len(events)):
            raise ValueError("idx_fora_intervalo")
        hist = list(events[:idx + 1])          # fronteira causal explicita
        ev = hist[-1]
        dhash = _data_hash(hist)
        cfg_fp = self.config.fingerprint()

        def abstain(*reasons):
            return Decision("ABSTAIN", tuple(reasons), side, None, None,
                            dhash, ev.at + timedelta(minutes=1), cfg_fp)

        errs = ev.validate()
        if errs:
            return abstain("evento_invalido:" + ",".join(errs))
        if not ev.aggressor_verified:
            return abstain("agressao_nao_verificada")
        imb = _imbalance(ev)
        if imb is None:
            return abstain("agressao_ausente_ou_zero")
        if len(hist) <= self.config.lookback:
            return abstain("warmup_insuficiente")
        prev = hist[-self.config.lookback - 1:-1]
        window = prev + [ev]
        for a, b in zip(window, window[1:]):
            if b.at - a.at != timedelta(minutes=1) or a.contract != b.contract \
                    or a.asset != b.asset:
                return abstain("lacuna_ou_troca_sessao_contrato")
        prev_imb = []
        for p in prev:
            if p.validate() or not p.aggressor_verified:
                return abstain("historico_invalido_ou_nao_verificado")
            pi = _imbalance(p)
            if pi is None:
                return abstain("agressao_historica_ausente")
            prev_imb.append(pi)
        ofi_aligned = None
        if ev.book_verified and ev.ofi_normalized is not None:
            ofi_aligned = side * ev.ofi_normalized
        elif self.config.require_book:
            return abstain("book_ofi_exigido_mas_nao_verificado")

        displacement = side * (ev.close_ticks - ev.open_ticks)
        bar_range = max(ev.high_ticks - ev.low_ticks, 1)
        features = FeatureVector(
            version=self.config.feature_version, at=ev.at, asset=ev.asset,
            contract=ev.contract, side=side,
            imbalance_aligned=side * imb,
            price_response_efficiency=displacement / bar_range,
            continuity=sum(1 for pi in prev_imb if side * pi > 0) / len(prev_imb),
            displacement_ticks=displacement, ofi_aligned=ofi_aligned)
        w = self.config.weights
        score = (w[0] * features.imbalance_aligned
                 + w[1] * max(-1.0, min(1.0, features.price_response_efficiency))
                 + w[2] * (2 * features.continuity - 1)
                 + w[3] * max(-1.0, min(1.0, displacement / 20.0)))
        if not math.isfinite(score):
            return abstain("score_nao_finito")
        reasons = []
        if features.imbalance_aligned < self.config.imbalance_min:
            reasons.append("imbalance_abaixo_minimo")
        if score < self.config.score_threshold:
            reasons.append("score_abaixo_limiar")
        status = "REJECT" if reasons else "ACCEPT"
        return Decision(status, tuple(reasons), side, score, features,
                        dhash, ev.at + timedelta(minutes=1), cfg_fp)

    def build_plan(self, decision, *, entry_ref_ticks, created_at,
                   stop_offset_ticks=10, target_offset_ticks=20,
                   max_hold_minutes=5, quantity=1, slippage_ticks=1,
                   valid_seconds=60):
        """ACCEPT -> TradePlan do gate; REJECT/ABSTAIN -> None (sem plano)."""
        if decision.status != "ACCEPT":
            return None
        f = decision.features
        side = decision.side
        return TradePlan(
            asset=f.asset, contract=f.contract, side=side, quantity=quantity,
            entry_ref_ticks=entry_ref_ticks,
            stop_ticks=entry_ref_ticks - side * stop_offset_ticks,
            target_ticks=entry_ref_ticks + side * target_offset_ticks,
            max_hold_minutes=max_hold_minutes, created_at=created_at,
            valid_until=created_at + timedelta(seconds=valid_seconds),
            session=created_at.astimezone(SP_TZ).strftime("%Y-%m-%d"),
            config_version=self.config.version, cost_brl=COST_BRL[f.asset],
            slippage_ticks=slippage_ticks, data_hash=decision.data_hash,
            decision_id=decision.decision_id,
            idempotency_key="qf-adapter-" + decision.decision_id,
            data_timestamp=decision.data_timestamp)

    def submit_to_gate(self, gate, decision, **plan_kw):
        """Avalia no gate (sem consumir). ABSTAIN/REJECT nem chega ao gate."""
        plan = self.build_plan(decision, **plan_kw)
        if plan is None:
            return None, None, None
        verdict, auth = gate.evaluate(
            plan, data_timestamp=decision.data_timestamp)
        return plan, verdict, auth


# ---------------------------------------------------------------- testes
def _fixture(n=6, agg=(800.0, 200.0), start_min=15):
    base = datetime(2026, 12, 11, 9, start_min, tzinfo=SP_TZ)
    evs = []
    price = 34000
    for i in range(n):
        evs.append(Event(at=base + timedelta(minutes=i), asset="WIN",
                         contract="WINZ26", open_ticks=price,
                         high_ticks=price + 6, low_ticks=price - 2,
                         close_ticks=price + 4, agg_buy=agg[0], agg_sell=agg[1],
                         aggressor_verified=True))
        price += 4
    return evs


def _self_test():
    import unittest
    from dataclasses import replace

    class T(unittest.TestCase):
        def setUp(self):
            self.adapter = CausalAdapter()
            self.evs = _fixture()

        def test_accept_e_vetor_versionado(self):
            d = self.adapter.decide(self.evs, 5, 1)
            self.assertEqual(d.status, "ACCEPT")
            self.assertEqual(d.features.version, FEATURE_VERSION)
            self.assertAlmostEqual(d.features.imbalance_aligned, 0.6)
            self.assertEqual(len(d.data_hash), 64)

        def test_invariancia_ao_futuro(self):
            d1 = self.adapter.decide(self.evs, 5, 1)
            futuro = _fixture(3, agg=(1.0, 99999.0), start_min=21)
            futuro = [replace(e, open_ticks=99999, high_ticks=100010,
                              low_ticks=99990, close_ticks=100005)
                      for e in futuro]
            d2 = self.adapter.decide(self.evs + futuro, 5, 1)
            self.assertEqual(d1, d2)  # mutar/anexar futuro nao muda nada
            mutado = self.evs[:5] + [self.evs[5]] + futuro
            self.assertEqual(self.adapter.decide(mutado, 5, 1), d1)

        def test_abstencoes_fail_closed(self):
            casos = [
                [replace(e, aggressor_verified=False) for e in self.evs],
                [replace(e, agg_buy=0.0, agg_sell=0.0) for e in self.evs],
                [replace(e, agg_buy=float("nan")) for e in self.evs],
                self.evs[:3],  # warmup
            ]
            for evs in casos:
                d = self.adapter.decide(evs, len(evs) - 1, 1)
                self.assertEqual(d.status, "ABSTAIN", d)
                self.assertIsNone(self.adapter.build_plan(
                    d, entry_ref_ticks=34024,
                    created_at=datetime(2026, 12, 11, 9, 21, tzinfo=SP_TZ)))
            gap = self.evs[:5] + [replace(self.evs[5],
                                          at=self.evs[5].at + timedelta(minutes=5))]
            self.assertEqual(self.adapter.decide(gap, 5, 1).status, "ABSTAIN")
            book = CausalAdapter(AdapterConfig(require_book=True))
            self.assertEqual(book.decide(self.evs, 5, 1).status, "ABSTAIN")

        def test_reject_lado_contrario(self):
            d = self.adapter.decide(self.evs, 5, -1)
            self.assertEqual(d.status, "REJECT")

        def test_interface_gate_pass_e_block(self):
            d = self.adapter.decide(self.evs, 5, 1)
            created = datetime(2026, 12, 11, 9, 21, tzinfo=SP_TZ)
            gate = PaperGate(clock=lambda: created, policy=Policy())
            plan, verdict, auth = self.adapter.submit_to_gate(
                gate, d, entry_ref_ticks=34024, created_at=created)
            self.assertEqual(plan.data_hash, d.data_hash)
            self.assertEqual(verdict.status, "PASS", verdict.reasons)
            self.assertIsNotNone(auth)
            # fora da janela de entrada o gate bloqueia (adaptador nao forca)
            tarde = datetime(2026, 12, 11, 15, 0, tzinfo=SP_TZ)
            gate2 = PaperGate(clock=lambda: tarde, policy=Policy())
            _, v2, _ = self.adapter.submit_to_gate(
                gate2, d, entry_ref_ticks=34024, created_at=tarde)
            self.assertEqual(v2.status, "BLOCK")

        def test_config_invalida(self):
            with self.assertRaises(ValueError):
                CausalAdapter(AdapterConfig(weights=(0.5, 0.5, 0.5, 0.5)))
            with self.assertRaises(ValueError):
                CausalAdapter(AdapterConfig(feature_version="desconhecida"))

    suite = unittest.defaultTestLoader.loadTestsFromTestCase(T)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(_self_test())
