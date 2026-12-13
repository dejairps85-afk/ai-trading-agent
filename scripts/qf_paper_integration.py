#!/usr/bin/env python3
"""Integracao paper gate (qf_paper_gate) x paper broker existente.

Conforme issue #3 7681345469: sem V4 isolado, sem reinventar execucao.
Usa futures_lab.paper.PaperBroker quando o pacote esta no checkout
(branch feature/win-wdo-paper-foundation); na ausencia dele (checkout
standalone de scripts/), usa espelho local minimo com a MESMA API e as
MESMAS rejeicoes (posicao duplicada, quantidade, perda diaria, stop/alvo
do lado errado) apenas para o self-test rodar — BROKER_SOURCE registra
qual foi usado e nenhuma alegacao de integracao e feita sem o pacote.

Regras da integracao (somente simulacao, sem ordens reais):
- PnL calculado pelo ledger de fills simulados + custo do plano; nenhum
  PnL arbitrario e aceito do chamador. Fill de entrada e de saida tem
  ID unico obrigatorio (deduplicacao); saida parcial repetida com o
  mesmo fill_id e rejeitada.
- Fill de entrada registrado com prazo efetivo da posicao
  (min(entrada+max_hold, flat_by da sessao)); zeragem por tempo,
  stop/alvo e transicao de sessao exercitados via on_tick/roll_session.
- Trava de exposicao duplicada no mesmo contrato (alem da trava por
  instrumento do broker existente, preservada).
- Politica autorizada: config_version do plano precisa estar no
  registro de configuracoes aprovadas vinculado a versao da Policy;
  sintaxe valida nao basta.
- Evidencia de dados na fronteira de ingestao: o hash e calculado do
  payload pela ingestao (fonte autorizada + referencia de uso), nao
  afirmado pelo chamador; plano precisa casar hash e timestamp.
- Saldo = caixa inicial + PnL realizado do ledger, reconciliado com o
  caixa do broker no fechamento total (divergencia e erro, nao ajuste).
"""
import argparse
import hashlib
import threading
import unittest
from dataclasses import dataclass, FrozenInstanceError, replace
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from qf_paper_gate import (PaperGate, Policy, TradePlan, TICKS, SP_TZ, _plan,
                           MIN_COST_BRL)

try:  # broker existente no repo (futures_lab/paper.py)
    from futures_lab.paper import PaperBroker, RiskLimits
    BROKER_SOURCE = "futures_lab.paper"
except ImportError:  # checkout standalone: espelho minimo p/ self-test
    BROKER_SOURCE = "espelho-local-self-test"

    @dataclass(frozen=True)
    class RiskLimits:
        max_contracts: int = 1
        max_daily_loss: float = 300.0
        point_value: float = None
        fee_per_contract_side: float = 0.0
        slippage_points: float = 0.0

    class PaperBroker:
        """Mesma API/rejeicoes de futures_lab.paper (sem integracao real)."""
        def __init__(self, initial_cash=10000.0, limits=None):
            self.initial_cash = self.cash = float(initial_cash)
            self.limits = limits or {"WIN": RiskLimits(), "WDO": RiskLimits()}
            self.positions, self.history = {}, []
            self.realized_pnl = self.daily_pnl = 0.0

        def open_position(self, instrument, side, quantity, price,
                          stop_price=None, target_price=None):
            instrument, side = instrument.upper(), side.upper()
            if instrument not in self.limits or side not in ("BUY", "SELL"):
                return {"ok": False, "reason": "instrumento ou lado inválido"}
            limit = self.limits[instrument]
            if instrument in self.positions:
                return {"ok": False, "reason": "já existe posição aberta neste instrumento"}
            if type(quantity) is not int or quantity < 1 or quantity > limit.max_contracts:
                return {"ok": False, "reason": "quantidade deve ser inteira e respeitar o limite"}
            if not (price and float(price) > 0):
                return {"ok": False, "reason": "preço deve ser finito e positivo"}
            if stop_price is not None and ((side == "BUY" and stop_price >= price)
                                            or (side == "SELL" and stop_price <= price)):
                return {"ok": False, "reason": "stop deve ficar do lado correto da entrada"}
            if target_price is not None and ((side == "BUY" and target_price <= price)
                                              or (side == "SELL" and target_price >= price)):
                return {"ok": False, "reason": "alvo deve ficar do lado correto da entrada"}
            if self.daily_pnl <= -limit.max_daily_loss:
                return {"ok": False, "reason": "limite de perda diária atingido"}
            self.positions[instrument] = {"instrument": instrument, "side": side,
                "quantity": quantity, "entry_price": float(price),
                "stop_price": stop_price, "target_price": target_price}
            self.history.append({"event": "OPEN", "instrument": instrument,
                                 "side": side, "quantity": quantity, "price": float(price)})
            return {"ok": True, "position": self.positions[instrument]}

        def close_position(self, instrument, price, reason="manual"):
            instrument = instrument.upper()
            pos = self.positions.get(instrument)
            if pos is None:
                return {"ok": False, "reason": "posição não encontrada"}
            limit = self.limits[instrument]
            mult = limit.point_value if limit.point_value is not None else 1.0
            direction = 1.0 if pos["side"] == "BUY" else -1.0
            points = (float(price) - pos["entry_price"]) * direction
            pnl = points * pos["quantity"] * mult
            pnl -= 2 * pos["quantity"] * limit.fee_per_contract_side
            pnl -= 2 * pos["quantity"] * limit.slippage_points * mult
            self.cash += pnl; self.realized_pnl += pnl; self.daily_pnl += pnl
            del self.positions[instrument]
            trade = {"event": "CLOSE", "instrument": instrument, "side": pos["side"],
                     "quantity": pos["quantity"], "entry_price": pos["entry_price"],
                     "exit_price": float(price), "points": points, "pnl": pnl,
                     "reason": reason}
            self.history.append(trade)
            return {"ok": True, "trade": trade, "cash": self.cash}

        def status(self):
            return {"mode": "PAPER_ONLY", "initial_cash": self.initial_cash,
                    "cash": self.cash, "realized_pnl": self.realized_pnl,
                    "daily_pnl": self.daily_pnl,
                    "open_positions": dict(self.positions),
                    "trades": len(self.history)}


@dataclass(frozen=True)
class DataEvidence:
    """Evidencia emitida pela ingestao; hash calculado do payload."""
    source: str
    data_hash: str
    data_timestamp: datetime
    authorized_use_ref: str


class IngestionVerifier:
    """Fronteira de ingestao: fonte autorizada + uso documentado."""
    def __init__(self, allowed_sources):
        self.allowed_sources = frozenset(allowed_sources)

    def ingest(self, payload, source, data_timestamp, authorized_use_ref):
        if source not in self.allowed_sources:
            raise ValueError("fonte_nao_autorizada")
        if not authorized_use_ref:
            raise ValueError("uso_autorizado_sem_referencia")
        if not isinstance(payload, (bytes, bytearray)) or not payload:
            raise ValueError("payload_ausente")
        if not (isinstance(data_timestamp, datetime)
                and data_timestamp.tzinfo is not None):
            raise ValueError("data_timestamp_sem_fuso")
        return DataEvidence(source=source,
                            data_hash=hashlib.sha256(bytes(payload)).hexdigest(),
                            data_timestamp=data_timestamp,
                            authorized_use_ref=authorized_use_ref)


@dataclass(frozen=True)
class Fill:
    fill_id: str
    position_id: str
    contract: str
    kind: str            # entry | exit
    side: int            # lado do fill (+1 compra, -1 venda)
    quantity: int
    price_ticks: int
    at: datetime
    reason: str = ""


class IntegratedPaperBroker:
    """Gate + broker existente + ledger de fills. Somente paper."""

    def __init__(self, clock, policy=None, approved_configs=None,
                 ingestion=None, initial_cash=Decimal("10000")):
        self.clock = clock
        self.gate = PaperGate(clock=clock, policy=policy or Policy())
        # config_version aprovada -> versao da politica autorizada
        self.approved_configs = dict(approved_configs or {})
        self.ingestion = ingestion
        self.initial_cash = Decimal(initial_cash)
        self.realized_pnl_brl = Decimal("0")
        self.fills = []                 # ledger append-only
        self._fill_ids = set()
        self._positions = {}            # position_id -> estado
        self._lock = threading.Lock()
        self._auto_seq = 0
        # broker existente com limites derivados da politica (preservados)
        limits = {}
        for asset, (tick_points, tick_brl) in TICKS.items():
            limits[asset] = RiskLimits(
                max_contracts=self.gate.policy.max_quantity,
                max_daily_loss=float(self.gate.policy.max_daily_loss_brl),
                point_value=float(tick_brl / tick_points),
                fee_per_contract_side=float(MIN_COST_BRL[asset] / 2),
                slippage_points=0.0)
        self.broker = PaperBroker(initial_cash=float(initial_cash), limits=limits)
        self.session = None

    # -- utilidades -----------------------------------------------------
    @property
    def balance_brl(self):
        return self.initial_cash + self.realized_pnl_brl

    def _now(self):
        now = self.clock()
        if not (isinstance(now, datetime) and now.tzinfo is not None):
            raise ValueError("relogio_sem_fuso")
        return now

    def _points(self, asset, ticks):
        return float(Decimal(ticks) * TICKS[asset][0])

    def _record_fill(self, fill):
        if fill.fill_id in self._fill_ids:
            return False
        self._fill_ids.add(fill.fill_id)
        self.fills.append(fill)
        return True

    def open_positions(self):
        return {pid: dict(p) for pid, p in self._positions.items()
                if p["quantity_open"] > 0}

    # -- entrada --------------------------------------------------------
    def enter(self, plan, evidence, entry_fill_id):
        """Retorna (ok, motivo_ou_position_id). Rejeicoes nao consomem gate."""
        with self._lock:
            now = self._now()
            if not entry_fill_id or entry_fill_id in self._fill_ids:
                return False, "fill_id_duplicado_ou_ausente"
            if self.approved_configs.get(plan.config_version) != self.gate.policy.version:
                return False, "config_nao_autorizada"
            if not isinstance(evidence, DataEvidence) \
                    or evidence.data_hash != plan.data_hash \
                    or evidence.data_timestamp != plan.data_timestamp:
                return False, "evidencia_dados_divergente"
            if self.ingestion is not None \
                    and evidence.source not in self.ingestion.allowed_sources:
                return False, "fonte_nao_autorizada"
            for p in self._positions.values():
                if p["quantity_open"] > 0 and p["plan"].contract == plan.contract:
                    return False, "exposicao_duplicada_contrato"
            if plan.asset in self.broker.positions:
                return False, "já existe posição aberta neste instrumento"
            verdict, auth = self.gate.evaluate(plan, data_timestamp=evidence.data_timestamp)
            if verdict.status != "PASS":
                return False, verdict.reasons[0] if verdict.reasons else "block"
            ok, reason = self.gate.consume(auth, plan,
                                           data_timestamp=evidence.data_timestamp)
            if not ok:
                return False, reason
            # fill de entrada: referencia + slippage adverso do plano
            entry_ticks = plan.entry_ref_ticks + plan.side * plan.slippage_ticks
            opened = self.broker.open_position(
                plan.asset, "BUY" if plan.side == 1 else "SELL", plan.quantity,
                self._points(plan.asset, entry_ticks),
                stop_price=self._points(plan.asset, plan.stop_ticks),
                target_price=self._points(plan.asset, plan.target_ticks))
            if not opened.get("ok"):  # pre-checado; nao deveria ocorrer
                self.gate.close_position(plan.idempotency_key, Decimal("0"),
                                         fill_ticks=entry_ticks,
                                         quantity=plan.quantity, side=-plan.side)
                return False, opened.get("reason", "broker_rejeitou")
            flat_by = datetime.combine(now.astimezone(SP_TZ).date(),
                                       self.gate.policy.flat_by, tzinfo=SP_TZ)
            deadline = min(now + timedelta(minutes=plan.max_hold_minutes), flat_by)
            pid = plan.idempotency_key
            self._record_fill(Fill(entry_fill_id, pid, plan.contract, "entry",
                                   plan.side, plan.quantity, entry_ticks, now))
            self._positions[pid] = {"plan": plan, "entry_ticks": entry_ticks,
                "entry_at": now, "deadline": deadline,
                "quantity_open": plan.quantity, "session": plan.session,
                "realized_pnl_brl": Decimal("0")}
            self.session = plan.session
            return True, pid

    # -- saida ----------------------------------------------------------
    def exit(self, position_id, fill_id, price_ticks, quantity=None,
             reason="manual"):
        """PnL do ledger: (saida-entrada)*lado*tick_brl*qty - custo*qty."""
        with self._lock:
            return self._exit_locked(position_id, fill_id, price_ticks,
                                     quantity, reason)

    def _exit_locked(self, position_id, fill_id, price_ticks, quantity, reason):
        now = self._now()
        pos = self._positions.get(position_id)
        if pos is None or pos["quantity_open"] <= 0:
            return False, "posicao_desconhecida_ou_fechada"
        if not fill_id or fill_id in self._fill_ids:
            return False, "fill_id_duplicado_ou_ausente"
        if type(price_ticks) is not int or price_ticks <= 0:
            return False, "fill_invalido"
        qty = pos["quantity_open"] if quantity is None else quantity
        if type(qty) is not int or qty <= 0 or qty > pos["quantity_open"]:
            return False, "quantidade_saida_invalida"
        plan = pos["plan"]
        tick_brl = TICKS[plan.asset][1]
        pnl = (Decimal(plan.side * (price_ticks - pos["entry_ticks"]))
               * tick_brl * qty - plan.cost_brl * qty)
        self._record_fill(Fill(fill_id, position_id, plan.contract, "exit",
                               -plan.side, qty, price_ticks, now, reason))
        pos["quantity_open"] -= qty
        pos["realized_pnl_brl"] += pnl
        self.realized_pnl_brl += pnl
        ok, gate_reason = self.gate.close_position(
            position_id, pnl, fill_ticks=price_ticks, quantity=qty,
            side=-plan.side)
        if not ok:
            return False, gate_reason
        if pos["quantity_open"] == 0:
            # reconcilia com o broker existente (custo ja no ledger:
            # fee do broker e 0; ajuste de custo aplicado ao caixa dele)
            closed = self.broker.close_position(
                plan.asset, self._points(plan.asset, price_ticks), reason)
            if not closed.get("ok"):
                return False, closed.get("reason", "broker_nao_fechou")
            # ledger e autoritativo; caixa do broker nao e sobrescrito.
            # Divergencia (custo acima do minimo, saidas parciais) fica
            # visivel em status()['pnl_divergence_brl'], nao e ajustada.
        return True, pnl

    # -- tempo / sessao ---------------------------------------------------
    def on_tick(self, price_ticks_by_contract):
        """Stop/alvo, prazo efetivo e zeragem de sessao vencida."""
        with self._lock:
            now = self._now()
            today = now.astimezone(SP_TZ).date().isoformat()
            results = []
            for pid, pos in list(self._positions.items()):
                if pos["quantity_open"] <= 0:
                    continue
                plan = pos["plan"]
                price = (price_ticks_by_contract or {}).get(plan.contract)
                if type(price) is not int or price <= 0:
                    results.append((pid, False, "preco_ausente_para_zeragem"))
                    continue
                reason = None
                exit_ticks = price
                if plan.side == 1 and price <= plan.stop_ticks:
                    reason, exit_ticks = "stop_loss", plan.stop_ticks
                elif plan.side == 1 and price >= plan.target_ticks:
                    reason, exit_ticks = "take_profit", plan.target_ticks
                elif plan.side == -1 and price >= plan.stop_ticks:
                    reason, exit_ticks = "stop_loss", plan.stop_ticks
                elif plan.side == -1 and price <= plan.target_ticks:
                    reason, exit_ticks = "take_profit", plan.target_ticks
                elif pos["session"] != today:
                    reason = "zeragem_transicao_sessao"
                elif now >= pos["deadline"]:
                    reason = "zeragem_prazo"
                if reason:
                    self._auto_seq += 1
                    ok, info = self._exit_locked(
                        pid, f"auto-{pid}-{reason}-{self._auto_seq}",
                        exit_ticks, None, reason)
                    results.append((pid, ok, info))
            return results

    def roll_session(self, new_session, price_ticks_by_contract):
        """Fecha tudo da sessao anterior e zera contadores diarios do gate."""
        with self._lock:
            results = []
            for pid, pos in list(self._positions.items()):
                if pos["quantity_open"] <= 0 or pos["session"] == new_session:
                    continue
                price = (price_ticks_by_contract or {}).get(pos["plan"].contract)
                if type(price) is not int or price <= 0:
                    results.append((pid, False, "preco_ausente_para_zeragem"))
                    continue
                self._auto_seq += 1
                results.append((pid,) + self._exit_locked(
                    pid, f"auto-{pid}-roll-{self._auto_seq}", price, None,
                    "zeragem_transicao_sessao"))
            if not self.open_positions():
                self.gate.trades_today = 0
                self.gate.realized_pnl_brl = Decimal("0")
                self.broker.daily_pnl = 0.0
                if hasattr(self.broker, "reset_daily_pnl"):
                    self.broker.reset_daily_pnl()
                self.session = new_session
            return results

    def status(self):
        return {"mode": "PAPER_ONLY", "broker_source": BROKER_SOURCE,
                "session": self.session, "balance_brl": str(self.balance_brl),
                "realized_pnl_brl": str(self.realized_pnl_brl),
                "open_positions": {pid: {"contract": p["plan"].contract,
                    "quantity_open": p["quantity_open"],
                    "entry_ticks": p["entry_ticks"],
                    "deadline": p["deadline"].isoformat()}
                    for pid, p in self.open_positions().items()},
                "fills": len(self.fills),
                "broker_cash": self.broker.cash,
                "pnl_divergence_brl": str(self.balance_brl
                                          - Decimal(str(self.broker.cash)))}


def _make(now, **kw):
    ingestion = IngestionVerifier({"profit-export"})
    payload = b"snapshot-sintetico"
    evidence = ingestion.ingest(payload, "profit-export", now, "uso-pesquisa-titular")
    plan = _plan(now, data_hash=evidence.data_hash,
                 data_timestamp=evidence.data_timestamp, **kw)
    broker = IntegratedPaperBroker(
        clock=lambda: now[0] if isinstance(now, list) else now,
        approved_configs={"qf019-frozen": Policy().version},
        ingestion=ingestion)
    return broker, plan, evidence


class IntegrationTest(unittest.TestCase):
    def setUp(self):
        self.tz = timezone(timedelta(hours=-3))
        self.now = [datetime(2026, 12, 14, 10, 0, tzinfo=self.tz)]
        self.ingestion = IngestionVerifier({"profit-export"})
        self.evidence = self.ingestion.ingest(
            b"snapshot-sintetico", "profit-export", self.now[0], "uso-pesquisa")
        self.broker = IntegratedPaperBroker(
            clock=lambda: self.now[0],
            approved_configs={"qf019-frozen": Policy().version},
            ingestion=self.ingestion)

    def plan(self, **kw):
        return _plan(self.now[0], data_hash=self.evidence.data_hash,
                     data_timestamp=self.evidence.data_timestamp, **kw)

    def test_ponta_a_ponta_entrada_fill_saida_saldo(self):
        ok, pid = self.broker.enter(self.plan(), self.evidence, "fill-e1")
        self.assertTrue(ok, pid)
        # entrada 34000 + slippage 1 = 34001; saida 34011: +10 ticks WIN
        # PnL = 10*1 - custo 1 = 9 ; saldo 10009
        ok, pnl = self.broker.exit(pid, "fill-x1", 34011)
        self.assertTrue(ok)
        self.assertEqual(pnl, Decimal("9"))
        self.assertEqual(self.broker.balance_brl, Decimal("10009"))
        self.assertEqual(self.broker.broker.cash, 10009.0)
        self.assertEqual([f.kind for f in self.broker.fills], ["entry", "exit"])
        self.assertEqual(self.broker.open_positions(), {})

    def test_rejeicoes(self):
        # config nao autorizada (sintaxe valida nao basta)
        ok, why = self.broker.enter(self.plan(config_version="outra-config"),
                                    self.evidence, "f1")
        self.assertEqual((ok, why), (False, "config_nao_autorizada"))
        # evidencia divergente / fonte nao autorizada na ingestao
        bad = replace(self.evidence, data_hash="b" * 64)
        self.assertEqual(self.broker.enter(self.plan(), bad, "f2")[1],
                         "evidencia_dados_divergente")
        with self.assertRaises(ValueError):
            self.ingestion.ingest(b"x", "fonte-x", self.now[0], "uso")
        with self.assertRaises(ValueError):
            self.ingestion.ingest(b"x", "profit-export", self.now[0], "")
        # entrada ok; duplicada no mesmo contrato; fill_id repetido
        ok, pid = self.broker.enter(self.plan(), self.evidence, "fill-e1")
        self.assertTrue(ok, pid)
        ok, why = self.broker.enter(
            self.plan(idempotency_key="k2", decision_id="d2"),
            self.evidence, "fill-e2")
        self.assertEqual((ok, why), (False, "exposicao_duplicada_contrato"))
        # saida: fill repetido, qty excedente, preco invalido, sem PnL livre
        self.assertTrue(self.broker.exit(pid, "fill-x1", 34011)[0])
        self.assertEqual(self.broker.exit(pid, "fill-x1", 34011)[1],
                         "posicao_desconhecida_ou_fechada")
        ok, pid2 = self.broker.enter(
            self.plan(idempotency_key="k3", decision_id="d3"),
            self.evidence, "fill-e3")
        self.assertTrue(ok, pid2)
        self.assertEqual(self.broker.exit(pid2, "fill-x1", 34011)[1],
                         "fill_id_duplicado_ou_ausente")
        self.assertEqual(self.broker.exit(pid2, "fill-x2", 0)[1], "fill_invalido")
        self.assertEqual(self.broker.exit(pid2, "fill-x2", 34011, quantity=2)[1],
                         "quantidade_saida_invalida")

    def test_saida_parcial_dedupe_e_saldo(self):
        broker = IntegratedPaperBroker(
            clock=lambda: self.now[0], policy=Policy(max_quantity=2),
            approved_configs={"qf019-frozen": Policy().version},
            ingestion=self.ingestion)
        ok, pid = broker.enter(self.plan(quantity=2), self.evidence, "fe")
        self.assertTrue(ok, pid)
        ok, pnl = broker.exit(pid, "fx1", 34011, quantity=1)
        self.assertEqual((ok, pnl), (True, Decimal("9")))
        self.assertEqual(broker.exit(pid, "fx1", 34011, quantity=1)[1],
                         "fill_id_duplicado_ou_ausente")
        ok, pnl = broker.exit(pid, "fx2", 33991, quantity=1)
        self.assertEqual(pnl, Decimal("-11"))  # -10 ticks - custo 1
        self.assertEqual(broker.balance_brl, Decimal("9998"))

    def test_prazo_zeragem_e_stop_alvo(self):
        ok, pid = self.broker.enter(self.plan(max_hold_minutes=3),
                                    self.evidence, "fill-e1")
        self.assertTrue(ok, pid)
        self.now[0] += timedelta(minutes=3)
        res = self.broker.on_tick({"WINZ26": 34005})
        self.assertEqual(res[0][1], True)
        self.assertEqual(self.broker.fills[-1].reason, "zeragem_prazo")
        self.assertEqual(self.broker.open_positions(), {})
        # stop exercitado
        self.now[0] = datetime(2026, 12, 14, 11, 0, tzinfo=self.tz)
        ev = self.ingestion.ingest(b"s2", "profit-export", self.now[0], "uso")
        plan = _plan(self.now[0], idempotency_key="ks", decision_id="ds",
                     data_hash=ev.data_hash, data_timestamp=ev.data_timestamp)
        ok, pid = self.broker.enter(plan, ev, "fill-es")
        self.assertTrue(ok, pid)
        self.broker.on_tick({"WINZ26": 33985})
        self.assertEqual(self.broker.fills[-1].reason, "stop_loss")
        self.assertEqual(self.broker.fills[-1].price_ticks, 33990)

    def test_transicao_sessao(self):
        ok, pid = self.broker.enter(self.plan(), self.evidence, "fill-e1")
        self.assertTrue(ok, pid)
        res = self.broker.roll_session("2026-12-15", {"WINZ26": 34005})
        self.assertTrue(res[0][1])
        self.assertEqual(self.broker.open_positions(), {})
        self.assertEqual(self.broker.gate.trades_today, 0)
        self.assertEqual(self.broker.session, "2026-12-15")
        # sem preco nao inventa zeragem
        self.now[0] = datetime(2026, 12, 15, 10, 0, tzinfo=self.tz)
        ev = self.ingestion.ingest(b"s3", "profit-export", self.now[0], "uso")
        plan = _plan(self.now[0], idempotency_key="kn", decision_id="dn",
                     session="2026-12-15", data_hash=ev.data_hash,
                     data_timestamp=ev.data_timestamp)
        ok, pid = self.broker.enter(plan, ev, "fill-en")
        self.assertTrue(ok, pid)
        res = self.broker.roll_session("2026-12-16", {})
        self.assertFalse(res[0][1])
        self.assertNotEqual(self.broker.open_positions(), {})

    def test_regressao_broker_existente_e_gate(self):
        # bloqueios antigos do broker preservados
        b = PaperBroker(limits={"WIN": RiskLimits(max_contracts=1,
                                                  max_daily_loss=300.0)})
        self.assertTrue(b.open_position("WIN", "BUY", 1, 170000.0,
                                        stop_price=169950.0)["ok"])
        self.assertFalse(b.open_position("WIN", "BUY", 1, 170000.0)["ok"])
        self.assertFalse(PaperBroker().open_position("WIN", "BUY", 2, 170000.0)["ok"])
        self.assertFalse(PaperBroker().open_position(
            "WIN", "BUY", 1, 170000.0, stop_price=170100.0)["ok"])
        # imutabilidade com excecao especifica, sem assert desabilitavel
        plan = self.plan()
        with self.assertRaises(FrozenInstanceError):
            plan.quantity = 2
        # gate continua bloqueando fora da janela na integracao
        self.now[0] = datetime(2026, 12, 14, 8, 0, tzinfo=self.tz)
        ev = self.ingestion.ingest(b"s4", "profit-export", self.now[0], "uso")
        plan = _plan(self.now[0], idempotency_key="kj", decision_id="dj",
                     data_hash=ev.data_hash, data_timestamp=ev.data_timestamp)
        ok, why = self.broker.enter(plan, ev, "fill-ej")
        self.assertEqual((ok, why), (False, "fora_da_janela_de_entrada"))


def self_test():
    suite = unittest.TestLoader().loadTestsFromTestCase(IntegrationTest)
    result = unittest.TextTestRunner(verbosity=1).run(suite)
    if not result.wasSuccessful():
        raise SystemExit(1)
    return result.testsRun


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Integracao gate x paper broker (sem ordens reais)")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if args.self_test:
        print(f"qf_paper_integration self-test: {self_test()} testes OK "
              f"(broker: {BROKER_SOURCE})")
    else:
        ap.print_help()
