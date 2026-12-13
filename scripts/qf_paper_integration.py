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
- Fonte contabil unica: o ledger de fills. Cada fill de saida registra
  bruto/custo/liquido e e reconciliado na hora (soma dos fills ==
  realizado == saldo - caixa inicial; parcial incluida). O broker e
  espelho de execucao: fee por lado = custo do plano/2 e
  slippage_points=0 (slippage ja esta no preco do fill, sem dupla
  contagem); no fechamento total ele fecha no preco medio ponderado
  das saidas parciais e o caixa dele tem de igualar o saldo do ledger.
- on_tick/roll_session recebem preco OBSERVADO: o fill de saida e o
  observado piorado uma unica vez pelo slippage do plano (gap alem do
  stop nao vira fill no stop teorico). exit() manual recebe preco de
  FILL, sem slippage adicional.
- Transacao gate+ledger+broker: enter/exit sao atomicos; qualquer
  rejeicao/falha no meio restaura os tres estados (retry nao queima
  idempotencia nem autorizacao).
- DataEvidence so vale emitida por esta instancia do IngestionVerifier
  (token opaco registrado por identidade); construir/copiar nao vale.
- roll_session: new_session precisa ser a data America/Sao_Paulo do
  relogio e estritamente maior que a atual; data arbitraria/futura
  nao fecha nada nem zera contadores. Entrada bloqueada com posicao
  aberta de sessao anterior. Ledger de fills e autoritativo (saldo/
  realizado derivados dele); transacao registra commit/abort em
  tx_log append-only fora do rollback.
- CI com broker original: --require-original-broker falha se cair no
  espelho local; se o pacote futures_lab existe no checkout, erro de
  import dele propaga em vez de mascarar com o espelho.
"""
import argparse
import copy
import hashlib
import importlib.util
import os
import secrets
import sys
import threading
import unittest
from dataclasses import dataclass, field, FrozenInstanceError, replace
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

from qf_paper_gate import PaperGate, Policy, TICKS, SP_TZ, _plan

# repo root (pai de scripts/) no path p/ achar futures_lab no CI
_REPO_ROOT = str(Path(__file__).resolve().parent.parent)
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

if importlib.util.find_spec("futures_lab") is not None \
        and importlib.util.find_spec("futures_lab.paper") is not None:
    from futures_lab.paper import PaperBroker, RiskLimits
    BROKER_SOURCE = "futures_lab.paper"
else:  # checkout standalone: espelho minimo p/ self-test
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
    """Evidencia emitida pela ingestao; hash calculado do payload.

    So vale se emitida e registrada por uma instancia de
    IngestionVerifier: token opaco conferido por identidade. Construir
    direto ou copiar via replace() nao emite evidencia valida.
    """
    source: str
    data_hash: str
    data_timestamp: datetime
    authorized_use_ref: str
    token: str = field(default="", repr=False, compare=False)


class IngestionVerifier:
    """Fronteira de ingestao: fonte autorizada + uso documentado."""
    def __init__(self, allowed_sources):
        self.allowed_sources = frozenset(allowed_sources)
        self._issued = {}  # token -> DataEvidence emitida (identidade)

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
        evidence = DataEvidence(
            source=source,
            data_hash=hashlib.sha256(bytes(payload)).hexdigest(),
            data_timestamp=data_timestamp,
            authorized_use_ref=authorized_use_ref,
            token=secrets.token_hex(32))
        self._issued[evidence.token] = evidence
        return evidence

    def verify(self, evidence):
        """True somente para a instancia exata emitida por este verifier."""
        return (isinstance(evidence, DataEvidence)
                and bool(evidence.token)
                and self._issued.get(evidence.token) is evidence)


@dataclass(frozen=True)
class Fill:
    fill_id: str
    position_id: str
    contract: str
    kind: str            # entry | exit
    side: int            # lado do fill (+1 compra, -1 venda)
    quantity: int
    price_ticks: int     # preco do FILL (slippage ja aplicado uma vez)
    at: datetime
    reason: str = ""
    # contabilidade do fill (fonte unica = ledger): saida registra
    # bruto (movimento de preco), custo ida-e-volta da quantidade e
    # liquido = bruto - custo. Entrada: zeros (custo cobrado na saida,
    # uma vez por contrato, somando as parciais).
    gross_brl: Decimal = Decimal("0")
    cost_brl: Decimal = Decimal("0")
    net_brl: Decimal = Decimal("0")
    observed_ticks: int = None  # preco observado que gerou o fill, se houver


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
        self._last_now = None
        self.tx_log = []  # commit/abort append-only, fora do rollback
        # broker existente com limites derivados da politica (preservados).
        # fee/slippage do broker comecam zerados: quem cobra custo e o
        # ledger (custo do plano) e slippage ja vai no preco do fill.
        # Na entrada, fee_per_contract_side vira custo_do_plano/2 para o
        # caixa-espelho reconciliar com o ledger no fechamento total.
        limits = {}
        for asset, (tick_points, tick_brl) in TICKS.items():
            limits[asset] = RiskLimits(
                max_contracts=self.gate.policy.max_quantity,
                max_daily_loss=float(self.gate.policy.max_daily_loss_brl),
                point_value=float(tick_brl / tick_points),
                fee_per_contract_side=0.0,
                slippage_points=0.0)
        self.broker = PaperBroker(initial_cash=float(initial_cash), limits=limits)
        self.session = None
        self._session_floor = None  # maior sessao ja vista (roll monotonico)

    # -- utilidades -----------------------------------------------------
    @property
    def realized_pnl_brl(self):
        # ledger autoritativo: realizado derivado dos fills de saida
        return sum((f.net_brl for f in self.fills if f.kind == "exit"),
                   Decimal("0"))

    @realized_pnl_brl.setter
    def realized_pnl_brl(self, value):
        self._realized_cache = Decimal(value)  # compat snapshot; nao autoritativo

    @property
    def balance_brl(self):
        return self.initial_cash + self.realized_pnl_brl

    def _now(self):
        now = self.clock()
        if not (isinstance(now, datetime) and now.tzinfo is not None):
            raise ValueError("relogio_sem_fuso")
        if self._last_now is not None and now < self._last_now:
            raise ValueError("relogio_regressivo")
        self._last_now = now
        return now

    def _points(self, asset, ticks):
        return float(Decimal(ticks) * TICKS[asset][0])

    # -- transacao gate+ledger+broker ------------------------------------
    def _snapshot(self):
        gate = self.gate
        return {
            "gate": (gate.realized_pnl_brl, gate.trades_today,
                     set(gate._seen_keys), copy.deepcopy(gate._authorizations),
                     copy.deepcopy(gate._positions)),
            "ledger": (list(self.fills), set(self._fill_ids),
                       copy.deepcopy(self._positions), self.realized_pnl_brl,
                       self.session, self._session_floor, self._auto_seq),
            "broker": copy.deepcopy(self.broker.__dict__),
        }

    def _restore(self, snap):
        gate = self.gate
        (gate.realized_pnl_brl, gate.trades_today, gate._seen_keys,
         gate._authorizations, gate._positions) = snap["gate"]
        (self.fills, self._fill_ids, self._positions,
         self.realized_pnl_brl, self.session, self._session_floor,
         self._auto_seq) = snap["ledger"]
        self.broker.__dict__.clear()
        self.broker.__dict__.update(snap["broker"])
        # relogio monotonico e log de eventos do gate NAO retrocedem:
        # sao trilha de auditoria, nao estado contabil.

    def _transact(self, fn):
        """Executa fn() -> (ok, info); se nao ok, restaura os 3 estados."""
        snap = self._snapshot()
        try:
            result = fn()
        except Exception as exc:
            self._restore(snap)
            self.tx_log.append({"kind": "abort", "reason": type(exc).__name__})
            raise
        if not result[0]:
            self._restore(snap)
            self.tx_log.append({"kind": "abort", "reason": str(result[1])})
        else:
            self.tx_log.append({"kind": "commit", "reason": str(result[1])})
        return result

    def _reconcile(self):
        """Invariantes contabeis apos cada fill; (ok, motivo)."""
        exits = [f for f in self.fills if f.kind == "exit"]
        if sum((f.net_brl for f in exits), Decimal("0")) != self.realized_pnl_brl:
            return False, "reconciliacao_ledger_divergente"
        if self.balance_brl != self.initial_cash + self.realized_pnl_brl:
            return False, "reconciliacao_saldo_divergente"
        for pid, pos in self._positions.items():
            own = [f for f in exits if f.position_id == pid]
            if sum((f.net_brl for f in own), Decimal("0")) != pos["realized_pnl_brl"]:
                return False, "reconciliacao_posicao_divergente"
            exited = sum(f.quantity for f in own)
            if pos["quantity_open"] != pos["plan"].quantity - exited:
                return False, "reconciliacao_quantidade_divergente"
            for f in own:
                if f.net_brl != f.gross_brl - f.cost_brl:
                    return False, "reconciliacao_fill_divergente"
        # caixa-espelho do broker: igual ao saldo menos o realizado
        # parcial de posicoes ainda abertas (broker so fecha no total,
        # no preco medio ponderado, com fee = custo do plano).
        pending = sum((p["realized_pnl_brl"] for p in self._positions.values()
                       if p["quantity_open"] > 0), Decimal("0"))
        broker_cash = Decimal(str(self.broker.cash))
        if abs((self.balance_brl - pending) - broker_cash) > Decimal("0.000001"):
            return False, "reconciliacao_broker_divergente"
        return True, "ok"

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
        """Retorna (ok, motivo_ou_position_id). Atomico: rejeicao em
        qualquer etapa (gate, broker, reconciliacao) nao consome nada."""
        with self._lock:
            return self._transact(
                lambda: self._enter_locked(plan, evidence, entry_fill_id))

    def _enter_locked(self, plan, evidence, entry_fill_id):
        now = self._now()
        if not entry_fill_id or entry_fill_id in self._fill_ids:
            return False, "fill_id_duplicado_ou_ausente"
        if self.approved_configs.get(plan.config_version) != self.gate.policy.version:
            return False, "config_nao_autorizada"
        if not isinstance(evidence, DataEvidence) \
                or evidence.data_hash != plan.data_hash \
                or evidence.data_timestamp != plan.data_timestamp:
            return False, "evidencia_dados_divergente"
        if self.ingestion is None:
            return False, "ingestao_ausente"
        if not self.ingestion.verify(evidence):
            return False, "evidencia_nao_emitida"
        today_sp = now.astimezone(SP_TZ).date().isoformat()
        if any(p["quantity_open"] > 0 and p["session"] != today_sp
               for p in self._positions.values()):
            return False, "posicao_sessao_anterior_aberta"
        if self._session_floor is not None and plan.session < self._session_floor:
            return False, "sessao_anterior_ao_roll"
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
        # fill de entrada: referencia + slippage adverso do plano, uma vez.
        # Broker espelha com fee = custo do plano/2 por lado e
        # slippage_points=0: nada de slippage/custo em dobro.
        entry_ticks = plan.entry_ref_ticks + plan.side * plan.slippage_ticks
        tick_points, tick_brl = TICKS[plan.asset]
        self.broker.limits[plan.asset] = RiskLimits(
            max_contracts=self.gate.policy.max_quantity,
            max_daily_loss=float(self.gate.policy.max_daily_loss_brl),
            point_value=float(tick_brl / tick_points),
            fee_per_contract_side=float(plan.cost_brl / 2),
            slippage_points=0.0)
        opened = self.broker.open_position(
            plan.asset, "BUY" if plan.side == 1 else "SELL", plan.quantity,
            self._points(plan.asset, entry_ticks),
            stop_price=self._points(plan.asset, plan.stop_ticks),
            target_price=self._points(plan.asset, plan.target_ticks))
        if not opened.get("ok"):
            return False, opened.get("reason", "broker_rejeitou")
        flat_by = datetime.combine(now.astimezone(SP_TZ).date(),
                                   self.gate.policy.flat_by, tzinfo=SP_TZ)
        deadline = min(now + timedelta(minutes=plan.max_hold_minutes), flat_by)
        pid = plan.idempotency_key
        if not self._record_fill(Fill(entry_fill_id, pid, plan.contract, "entry",
                                      plan.side, plan.quantity, entry_ticks, now,
                                      observed_ticks=plan.entry_ref_ticks)):
            return False, "fill_id_duplicado_ou_ausente"
        self._positions[pid] = {"plan": plan, "entry_ticks": entry_ticks,
            "entry_at": now, "deadline": deadline,
            "quantity_open": plan.quantity, "session": plan.session,
            "realized_pnl_brl": Decimal("0")}
        self.session = plan.session
        self._session_floor = max(self._session_floor or plan.session, plan.session)
        ok, reason = self._reconcile()
        return (True, pid) if ok else (False, reason)

    # -- saida ----------------------------------------------------------
    def exit(self, position_id, fill_id, price_ticks, quantity=None,
             reason="manual"):
        """Saida manual: price_ticks e preco de FILL (slippage ja nele,
        nao reaplicar). PnL do ledger, atomico gate+ledger+broker."""
        with self._lock:
            return self._transact(lambda: self._exit_locked(
                position_id, fill_id, price_ticks, quantity, reason))

    def _exit_locked(self, position_id, fill_id, price_ticks, quantity, reason,
                     observed_ticks=None):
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
        gross = Decimal(plan.side * (price_ticks - pos["entry_ticks"])) * tick_brl * qty
        cost = plan.cost_brl * qty
        pnl = gross - cost
        if not self._record_fill(Fill(
                fill_id, position_id, plan.contract, "exit", -plan.side, qty,
                price_ticks, now, reason, gross_brl=gross, cost_brl=cost,
                net_brl=pnl, observed_ticks=observed_ticks)):
            return False, "fill_id_duplicado_ou_ausente"
        pos["quantity_open"] -= qty
        pos["realized_pnl_brl"] += pnl
        self.realized_pnl_brl += pnl
        ok, gate_reason = self.gate.close_position(
            position_id, pnl, fill_ticks=price_ticks, quantity=qty,
            side=-plan.side)
        if not ok:
            return False, gate_reason
        if pos["quantity_open"] == 0:
            # Broker fecha no preco medio ponderado de TODAS as saidas
            # (parciais incluidas): movimento bruto dele == bruto do
            # ledger e fee dele (custo/2 por lado) == custo do ledger.
            own = [f for f in self.fills
                   if f.kind == "exit" and f.position_id == position_id]
            avg_ticks = (sum(Decimal(f.price_ticks) * f.quantity for f in own)
                         / Decimal(plan.quantity))
            closed = self.broker.close_position(
                plan.asset, self._points(plan.asset, avg_ticks), reason)
            if not closed.get("ok"):
                return False, closed.get("reason", "broker_nao_fechou")
        ok, reason_rec = self._reconcile()
        return (True, pnl) if ok else (False, reason_rec)

    # -- tempo / sessao ---------------------------------------------------
    def _observed_exit_ticks(self, plan, observed_ticks):
        """Fill de saida a partir do preco OBSERVADO: piora uma unica
        vez pelo slippage do plano, no sentido adverso da saida."""
        return observed_ticks - plan.side * plan.slippage_ticks

    def on_tick(self, price_ticks_by_contract):
        """Stop/alvo, prazo efetivo e zeragem de sessao vencida.

        Preco e observado (nao fill): gap alem do stop/alvo preenche no
        observado piorado pelo slippage, nunca no nivel teorico.
        """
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
                if plan.side == 1 and price <= plan.stop_ticks:
                    reason = "stop_loss"
                elif plan.side == 1 and price >= plan.target_ticks:
                    reason = "take_profit"
                elif plan.side == -1 and price >= plan.stop_ticks:
                    reason = "stop_loss"
                elif plan.side == -1 and price <= plan.target_ticks:
                    reason = "take_profit"
                elif pos["session"] != today:
                    reason = "zeragem_transicao_sessao"
                elif now >= pos["deadline"]:
                    reason = "zeragem_prazo"
                if reason:
                    self._auto_seq += 1
                    fill_id = f"auto-{pid}-{reason}-{self._auto_seq}"
                    exit_ticks = self._observed_exit_ticks(plan, price)
                    ok, info = self._transact(lambda: self._exit_locked(
                        pid, fill_id, exit_ticks, None, reason,
                        observed_ticks=price))
                    results.append((pid, ok, info))
            return results

    def roll_session(self, new_session, price_ticks_by_contract):
        """Fecha tudo da sessao anterior e zera contadores diarios.

        Monotonica: new_session precisa ser data valida estritamente
        maior que a maior sessao ja vista; repetir/voltar nao zera
        contadores de novo. So avanca (e zera) se tudo fechou.
        """
        with self._lock:
            now = self._now()
            if new_session != now.astimezone(SP_TZ).date().isoformat():
                return [(None, False, "roll_session_data_divergente_sao_paulo")]
            try:
                datetime.strptime(new_session, "%Y-%m-%d")
            except (ValueError, TypeError):
                return [(None, False, "sessao_invalida")]
            floor = self._session_floor or self.session
            if floor is not None and new_session <= floor:
                return [(None, False, "roll_session_nao_monotonica")]
            results = []
            for pid, pos in list(self._positions.items()):
                if pos["quantity_open"] <= 0 or pos["session"] == new_session:
                    continue
                price = (price_ticks_by_contract or {}).get(pos["plan"].contract)
                if type(price) is not int or price <= 0:
                    results.append((pid, False, "preco_ausente_para_zeragem"))
                    continue
                self._auto_seq += 1
                fill_id = f"auto-{pid}-roll-{self._auto_seq}"
                exit_ticks = self._observed_exit_ticks(pos["plan"], price)
                results.append((pid,) + self._transact(lambda: self._exit_locked(
                    pid, fill_id, exit_ticks, None, "zeragem_transicao_sessao",
                    observed_ticks=price)))
            if not self.open_positions():
                self.gate.trades_today = 0
                self.gate.realized_pnl_brl = Decimal("0")
                self.broker.daily_pnl = 0.0
                if hasattr(self.broker, "reset_daily_pnl"):
                    self.broker.reset_daily_pnl()
                self.session = new_session
                self._session_floor = new_session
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
                # saldo - caixa do broker == realizado parcial de
                # posicoes abertas (broker so realiza no fechamento
                # total); zero quando tudo fechado e reconciliado.
                "broker_pending_realized_brl": format(
                    (self.balance_brl - Decimal(str(self.broker.cash))).normalize(),
                    "f"),
                "tx_log": list(self.tx_log), "reconciled": self._reconcile()[0]}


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
        # gap alem do stop: fill no observado 33985 - slippage 1, nao no stop
        self.assertEqual(self.broker.fills[-1].observed_ticks, 33985)
        self.assertEqual(self.broker.fills[-1].price_ticks, 33984)

    def test_transicao_sessao(self):
        ok, pid = self.broker.enter(self.plan(), self.evidence, "fill-e1")
        self.assertTrue(ok, pid)
        self.now[0] = datetime(2026, 12, 15, 9, 0, tzinfo=self.tz)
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
        self.now[0] = datetime(2026, 12, 16, 9, 0, tzinfo=self.tz)
        res = self.broker.roll_session("2026-12-16", {})
        self.assertFalse(res[0][1])
        self.assertNotEqual(self.broker.open_positions(), {})

    def test_parcial_custo_acima_minimo_reconcilia_cada_fill(self):
        broker = IntegratedPaperBroker(
            clock=lambda: self.now[0], policy=Policy(max_quantity=2),
            approved_configs={"qf019-frozen": Policy().version},
            ingestion=self.ingestion)
        ok, pid = broker.enter(self.plan(quantity=2, cost_brl=Decimal("3")),
                               self.evidence, "fe")
        self.assertTrue(ok, pid)
        ok, pnl = broker.exit(pid, "fx1", 34011, quantity=1)
        self.assertEqual((ok, pnl), (True, Decimal("7")))  # bruto10-custo3
        fill = broker.fills[-1]
        self.assertEqual((fill.gross_brl, fill.cost_brl, fill.net_brl),
                         (Decimal("10"), Decimal("3"), Decimal("7")))
        self.assertTrue(broker.status()["reconciled"])
        self.assertEqual(broker.status()["broker_pending_realized_brl"], "7")
        ok, pnl = broker.exit(pid, "fx2", 33991, quantity=1)
        self.assertEqual(pnl, Decimal("-13"))
        # fonte unica: saldo do ledger == caixa do broker (preco medio
        # ponderado 34001, fee total = custo 3x2), sem divergencia
        self.assertEqual(broker.balance_brl, Decimal("9994"))
        self.assertEqual(Decimal(str(broker.broker.cash)), broker.balance_brl)
        self.assertEqual(broker.status()["broker_pending_realized_brl"], "0")
        self.assertTrue(broker.status()["reconciled"])

    def test_evidencia_so_emitida(self):
        forged = DataEvidence(source="profit-export",
                              data_hash=self.evidence.data_hash,
                              data_timestamp=self.evidence.data_timestamp,
                              authorized_use_ref="uso-pesquisa")
        self.assertEqual(self.broker.enter(self.plan(), forged, "f1"),
                         (False, "evidencia_nao_emitida"))
        copied = replace(self.evidence)  # mesmo token, outra identidade
        self.assertEqual(self.broker.enter(self.plan(), copied, "f2"),
                         (False, "evidencia_nao_emitida"))
        other = IngestionVerifier({"profit-export"})
        ev_other = other.ingest(b"snapshot-sintetico", "profit-export",
                                self.now[0], "uso")
        self.assertEqual(self.broker.enter(self.plan(), ev_other, "f3"),
                         (False, "evidencia_nao_emitida"))
        sem_ingestao = IntegratedPaperBroker(
            clock=lambda: self.now[0],
            approved_configs={"qf019-frozen": Policy().version})
        self.assertEqual(sem_ingestao.enter(self.plan(), self.evidence, "f4"),
                         (False, "ingestao_ausente"))
        # rejeicoes nao queimaram idempotencia: entrada valida passa
        ok, pid = self.broker.enter(self.plan(), self.evidence, "fill-e1")
        self.assertTrue(ok, pid)

    def test_transacao_rollback_gate_ledger_broker(self):
        real_open = self.broker.broker.open_position
        self.broker.broker.open_position = lambda *a, **k: {"ok": False,
                                                            "reason": "broker_x"}
        ok, why = self.broker.enter(self.plan(), self.evidence, "fill-e1")
        self.assertEqual((ok, why), (False, "broker_x"))
        self.assertEqual(self.broker.gate.trades_today, 0)
        self.assertEqual(self.broker.fills, [])
        self.assertEqual(self.broker.open_positions(), {})
        self.broker.broker.open_position = real_open
        ok, pid = self.broker.enter(self.plan(), self.evidence, "fill-e1")
        self.assertTrue(ok, pid)  # retry com mesmo plano/fill funciona
        real_close = self.broker.broker.close_position
        self.broker.broker.close_position = lambda *a, **k: {"ok": False,
                                                             "reason": "broker_y"}
        ok, why = self.broker.exit(pid, "fill-x1", 34011)
        self.assertEqual((ok, why), (False, "broker_y"))
        self.assertNotEqual(self.broker.open_positions(), {})
        self.assertEqual(self.broker.realized_pnl_brl, Decimal("0"))
        self.assertEqual([f.kind for f in self.broker.fills], ["entry"])
        self.broker.broker.close_position = real_close
        ok, pnl = self.broker.exit(pid, "fill-x1", 34011)
        self.assertEqual((ok, pnl), (True, Decimal("9")))

    def test_roll_session_monotonica(self):
        ok, pid = self.broker.enter(self.plan(), self.evidence, "fill-e1")
        self.assertTrue(ok, pid)
        self.assertEqual(self.broker.roll_session("2026-12-14", {"WINZ26": 34005}),
                         [(None, False, "roll_session_nao_monotonica")])
        self.assertEqual(self.broker.roll_session("2026-12-13", {"WINZ26": 34005}),
                         [(None, False, "roll_session_data_divergente_sao_paulo")])
        self.assertEqual(self.broker.roll_session("2026-12-20", {"WINZ26": 34005}),
                         [(None, False, "roll_session_data_divergente_sao_paulo")])
        self.assertEqual(self.broker.gate.trades_today, 1)  # sem reset
        self.assertNotEqual(self.broker.open_positions(), {})
        self.now[0] = datetime(2026, 12, 15, 9, 0, tzinfo=self.tz)
        res = self.broker.roll_session("2026-12-15", {"WINZ26": 34005})
        self.assertTrue(res[0][1])
        self.assertEqual(self.broker.gate.trades_today, 0)
        # repetir a mesma sessao nao zera contadores de novo
        self.broker.gate.trades_today = 3
        self.assertEqual(self.broker.roll_session("2026-12-15", {}),
                         [(None, False, "roll_session_nao_monotonica")])
        self.assertEqual(self.broker.gate.trades_today, 3)

    def test_entrada_bloqueada_posicao_sessao_anterior_e_tx_log(self):
        ok, pid = self.broker.enter(self.plan(), self.evidence, "fill-e1")
        self.assertTrue(ok, pid)
        self.now[0] = datetime(2026, 12, 15, 10, 0, tzinfo=self.tz)
        ev = self.ingestion.ingest(b"s5", "profit-export", self.now[0], "uso")
        plan = _plan(self.now[0], idempotency_key="kn2", decision_id="dn2",
                     contract="WING27", session="2026-12-15",
                     data_hash=ev.data_hash, data_timestamp=ev.data_timestamp)
        self.assertEqual(self.broker.enter(plan, ev, "fill-e2"),
                         (False, "posicao_sessao_anterior_aberta"))
        kinds = [e["kind"] for e in self.broker.tx_log]
        self.assertEqual(kinds, ["commit", "abort"])  # rollback log fora do restore
        res = self.broker.roll_session("2026-12-15", {"WINZ26": 34005})
        self.assertTrue(res[0][1])
        ok, pid2 = self.broker.enter(plan, ev, "fill-e2")
        self.assertTrue(ok, pid2)
        # ledger autoritativo: saldo derivado dos fills
        self.assertEqual(self.broker.balance_brl,
                         self.broker.initial_cash + sum(
                             f.net_brl for f in self.broker.fills if f.kind == "exit"))

    def test_slippage_win_wdo_long_short(self):
        cases = [
            # asset, contract, side, entry, stop, target, cost, exit_fill, pnl
            ("WIN", "WINZ26", 1, 34000, 33990, 34020, Decimal("1"), 34011, Decimal("9")),
            ("WIN", "WINZ26", -1, 34000, 34010, 33980, Decimal("1"), 33989, Decimal("9")),
            ("WDO", "WDOF27", 1, 10000, 9990, 10020, Decimal("2.40"), 10011, Decimal("47.60")),
            ("WDO", "WDOF27", -1, 10000, 10010, 9980, Decimal("2.40"), 9989, Decimal("47.60")),
        ]
        for i, (asset, contract, side, entry, stop, target, cost, exit_fill, pnl) in enumerate(cases):
            broker = IntegratedPaperBroker(
                clock=lambda: self.now[0],
                approved_configs={"qf019-frozen": Policy().version},
                ingestion=self.ingestion)
            plan = self.plan(asset=asset, contract=contract, side=side,
                             entry_ref_ticks=entry, stop_ticks=stop,
                             target_ticks=target, cost_brl=cost,
                             idempotency_key=f"ks{i}", decision_id=f"ds{i}")
            ok, pid = broker.enter(plan, self.evidence, f"fe{i}")
            self.assertTrue(ok, pid)
            # slippage adverso na entrada: long +1, short -1
            self.assertEqual(broker.fills[-1].price_ticks, entry + side)
            ok, got = broker.exit(pid, f"fx{i}", exit_fill)
            self.assertEqual((ok, got), (True, pnl), (asset, side))
            self.assertTrue(broker.status()["reconciled"])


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


def self_test(require_original_broker=False):
    if require_original_broker and BROKER_SOURCE != "futures_lab.paper":
        raise SystemExit(
            f"broker original exigido, mas fonte e {BROKER_SOURCE}: "
            "futures_lab.paper nao encontrado no checkout")
    suite = unittest.TestLoader().loadTestsFromTestCase(IntegrationTest)
    result = unittest.TextTestRunner(verbosity=1).run(suite)
    if not result.wasSuccessful():
        raise SystemExit(1)
    return result.testsRun


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Integracao gate x paper broker (sem ordens reais)")
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--require-original-broker", action="store_true",
                    help="CI: falha se futures_lab.paper nao for o broker")
    args = ap.parse_args()
    if args.self_test:
        require = args.require_original_broker or \
            os.environ.get("QF_REQUIRE_ORIGINAL_BROKER") == "1"
        print(f"qf_paper_integration self-test: "
              f"{self_test(require_original_broker=require)} testes OK "
              f"(broker: {BROKER_SOURCE})")
    else:
        ap.print_help()
