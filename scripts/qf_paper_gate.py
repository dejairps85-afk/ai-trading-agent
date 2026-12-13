#!/usr/bin/env python3
"""QuantumFlow paper gate — itens 1-3 (issue #3, 7681114248/7681186215).

Camada exclusivamente paper/simulacao, sem ordens reais e sem codigo externo:
1. Plano imutavel obrigatorio (WIN/WDO): contrato, lado, quantidade, entrada
   de referencia, stop, alvo, tempo maximo, validade, sessao, versao de
   configuracao, custo/slippage, hash dos dados/decisao e idempotencia.
2. Fingerprint SHA-256 canonico integral do plano. Hash nao autentica autor
   nem impede reescrita sem ancora externa; registra-se raiz/versao.
3. Veredito unico PASS/BLOCK vinculado ao fingerprint, consumo unico,
   relogio injetavel, regras cumulativas (perda diaria realizada + risco
   aberto, frescor dos dados, limite de trades, janela de entrada).
   Saida/reducao de exposicao nunca e bloqueada pelo gate de entrada.
   Stop nao garante fill nem perda maxima; risco em BRL e ticks discretos.
"""
import argparse
import hashlib
import json
import threading
from dataclasses import dataclass, replace
from datetime import datetime, time, timedelta, timezone
from decimal import Decimal

# tick: (pontos por tick, BRL por tick por contrato)
TICKS = {"WIN": (Decimal("5"), Decimal("1")), "WDO": (Decimal("0.5"), Decimal("5"))}
GATE_VERSION = "qf-paper-gate-v1"


def _aware(dt):
    return isinstance(dt, datetime) and dt.tzinfo is not None and dt.utcoffset() is not None


@dataclass(frozen=True)
class TradePlan:
    asset: str                 # WIN | WDO
    contract: str              # ex. WINZ26
    side: int                  # +1 long, -1 short
    quantity: int
    entry_ref_ticks: int       # preco de referencia em ticks inteiros
    stop_ticks: int
    target_ticks: int
    max_hold_minutes: int
    created_at: datetime       # tz-aware
    valid_until: datetime      # tz-aware, > created_at
    session: str               # YYYY-MM-DD
    config_version: str
    cost_brl: Decimal          # ida e volta por contrato
    slippage_ticks: int
    data_hash: str             # sha256 hex dos dados da decisao
    decision_id: str
    idempotency_key: str

    def validate(self):
        errs = []
        if self.asset not in TICKS:
            errs.append("asset_invalido")
        if not self.contract or not self.contract.startswith(self.asset or ""):
            errs.append("contrato_invalido")
        if type(self.side) is not int or self.side not in (1, -1):
            errs.append("lado_invalido")
        if type(self.quantity) is not int or self.quantity <= 0:
            errs.append("quantidade_invalida")
        for name in ("entry_ref_ticks", "stop_ticks", "target_ticks",
                     "max_hold_minutes", "slippage_ticks"):
            if type(getattr(self, name)) is not int:
                errs.append(f"{name}_nao_inteiro")
        if not errs:
            if self.side == 1 and not (self.stop_ticks < self.entry_ref_ticks < self.target_ticks):
                errs.append("stop_alvo_long_invalidos")
            if self.side == -1 and not (self.target_ticks < self.entry_ref_ticks < self.stop_ticks):
                errs.append("stop_alvo_short_invalidos")
            if self.max_hold_minutes <= 0:
                errs.append("tempo_maximo_invalido")
            if self.slippage_ticks < 0:
                errs.append("slippage_invalido")
        if not _aware(self.created_at) or not _aware(self.valid_until):
            errs.append("timestamp_sem_fuso")
        elif self.valid_until <= self.created_at:
            errs.append("validade_invalida")
        try:
            datetime.strptime(self.session, "%Y-%m-%d")
        except (ValueError, TypeError):
            errs.append("sessao_invalida")
        if not isinstance(self.cost_brl, Decimal) or not self.cost_brl.is_finite() or self.cost_brl < 0:
            errs.append("custo_invalido")
        if not (isinstance(self.data_hash, str) and len(self.data_hash) == 64
                and all(c in "0123456789abcdef" for c in self.data_hash)):
            errs.append("data_hash_invalido")
        for name in ("config_version", "decision_id", "idempotency_key"):
            if not getattr(self, name):
                errs.append(f"{name}_ausente")
        return errs

    @property
    def risk_brl(self):
        """Risco planejado ate o stop + custo + slippage (nao e perda maxima garantida)."""
        tick_brl = TICKS[self.asset][1]
        ticks = abs(self.entry_ref_ticks - self.stop_ticks) + self.slippage_ticks
        return (Decimal(ticks) * tick_brl + self.cost_brl) * self.quantity

    def canonical(self):
        return {
            "gate_version": GATE_VERSION, "asset": self.asset,
            "contract": self.contract, "side": self.side,
            "quantity": self.quantity, "entry_ref_ticks": self.entry_ref_ticks,
            "stop_ticks": self.stop_ticks, "target_ticks": self.target_ticks,
            "max_hold_minutes": self.max_hold_minutes,
            "created_at": self.created_at.astimezone(timezone.utc).isoformat(),
            "valid_until": self.valid_until.astimezone(timezone.utc).isoformat(),
            "session": self.session, "config_version": self.config_version,
            "cost_brl": str(self.cost_brl), "slippage_ticks": self.slippage_ticks,
            "data_hash": self.data_hash, "decision_id": self.decision_id,
            "idempotency_key": self.idempotency_key,
        }

    def fingerprint(self):
        blob = json.dumps(self.canonical(), sort_keys=True,
                          separators=(",", ":"), ensure_ascii=True).encode()
        return hashlib.sha256(blob).hexdigest()


@dataclass(frozen=True)
class Verdict:
    status: str                # PASS | BLOCK
    reasons: tuple
    fingerprint: str
    idempotency_key: str
    issued_at: datetime
    expires_at: datetime
    gate_version: str = GATE_VERSION


class PaperGate:
    def __init__(self, clock=None, max_daily_loss_brl=Decimal("300"),
                 max_open_risk_brl=Decimal("300"), max_trades_per_session=10,
                 max_quantity=1, entry_start=time(9, 15), entry_end=time(13, 55),
                 max_data_age_seconds=120, verdict_ttl_seconds=60):
        self.clock = clock or (lambda: datetime.now(timezone.utc))
        self.max_daily_loss_brl = max_daily_loss_brl
        self.max_open_risk_brl = max_open_risk_brl
        self.max_trades_per_session = max_trades_per_session
        self.max_quantity = max_quantity
        self.entry_start, self.entry_end = entry_start, entry_end
        self.max_data_age_seconds = max_data_age_seconds
        self.verdict_ttl_seconds = verdict_ttl_seconds
        self.realized_pnl_brl = Decimal("0")
        self.open_risk_brl = Decimal("0")
        self.trades_today = 0
        self._seen_keys = set()
        self._consumed = set()
        self._lock = threading.Lock()
        self.events = []       # log append-only em memoria (ancora externa pendente)

    def _log(self, kind, verdict):
        prev = self.events[-1]["hash"] if self.events else "0" * 64
        payload = {"kind": kind, "status": verdict.status,
                   "fingerprint": verdict.fingerprint,
                   "idempotency_key": verdict.idempotency_key,
                   "reasons": list(verdict.reasons), "prev": prev}
        payload["hash"] = hashlib.sha256(json.dumps(
            payload, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        self.events.append(payload)

    def evaluate(self, plan, data_timestamp=None):
        """Veredito PASS/BLOCK vinculado ao fingerprint; nao consome."""
        now = self.clock()
        with self._lock:
            reasons = list(plan.validate()) if plan is not None else ["plano_ausente"]
            if plan is not None and not reasons:
                if plan.idempotency_key in self._seen_keys:
                    reasons.append("idempotencia_duplicada")
                if now >= plan.valid_until:
                    reasons.append("plano_expirado")
                if data_timestamp is None or not _aware(data_timestamp):
                    reasons.append("dados_ausentes")
                elif (now - data_timestamp).total_seconds() > self.max_data_age_seconds \
                        or data_timestamp > now:
                    reasons.append("dados_velhos_ou_futuros")
                if not (self.entry_start <= now.time() <= self.entry_end):
                    reasons.append("fora_da_janela_de_entrada")
                if plan.quantity > self.max_quantity:
                    reasons.append("quantidade_acima_do_limite")
                if self.trades_today >= self.max_trades_per_session:
                    reasons.append("limite_de_trades")
                # perda diaria: realizado negativo + risco aberto contam juntos
                if -self.realized_pnl_brl + self.open_risk_brl + plan.risk_brl \
                        > self.max_daily_loss_brl:
                    reasons.append("perda_diaria_mais_risco_aberto")
                if self.open_risk_brl + plan.risk_brl > self.max_open_risk_brl:
                    reasons.append("risco_aberto_acima_do_limite")
            fp = plan.fingerprint() if plan is not None and not plan.validate() else ""
            verdict = Verdict(
                status="BLOCK" if reasons else "PASS", reasons=tuple(reasons),
                fingerprint=fp,
                idempotency_key=plan.idempotency_key if plan else "",
                issued_at=now,
                expires_at=min(plan.valid_until, now + timedelta(seconds=self.verdict_ttl_seconds))
                if plan is not None and _aware(plan.valid_until) else now)
            if plan is not None:
                self._seen_keys.add(plan.idempotency_key)
            self._log("verdict", verdict)
            return verdict

    def consume(self, verdict, plan):
        """Consumo unico: so PASS, fingerprint exato, dentro da validade."""
        now = self.clock()
        with self._lock:
            if verdict.status != "PASS":
                return False, "veredito_block"
            if plan is None or verdict.fingerprint != plan.fingerprint() \
                    or verdict.idempotency_key != plan.idempotency_key:
                return False, "fingerprint_divergente"
            if verdict.fingerprint in self._consumed:
                return False, "aprovacao_ja_consumida"
            if now >= verdict.expires_at or now >= plan.valid_until:
                return False, "aprovacao_expirada"
            self._consumed.add(verdict.fingerprint)
            self.trades_today += 1
            self.open_risk_brl += plan.risk_brl
            self._log("consumed", verdict)
            return True, "ok"

    def can_exit(self, plan=None):
        """Saida/reducao de exposicao: sempre permitida no paper."""
        return True

    def close_position(self, plan, realized_pnl_brl):
        with self._lock:
            self.open_risk_brl = max(Decimal("0"), self.open_risk_brl - plan.risk_brl)
            self.realized_pnl_brl += Decimal(realized_pnl_brl)
            return True


def _plan(now, **kw):
    base = dict(asset="WIN", contract="WINZ26", side=1, quantity=1,
                entry_ref_ticks=34000, stop_ticks=33990, target_ticks=34020,
                max_hold_minutes=3, created_at=now,
                valid_until=now + timedelta(minutes=5), session="2026-12-14",
                config_version="qf019-frozen", cost_brl=Decimal("1"),
                slippage_ticks=1, data_hash="a" * 64, decision_id="d1",
                idempotency_key="k1")
    base.update(kw)
    return TradePlan(**base)


def self_test():
    n = 0
    def check(cond, label):
        nonlocal n
        assert cond, label
        n += 1
    tz = timezone(timedelta(hours=-3))
    now = [datetime(2026, 12, 14, 10, 0, tzinfo=tz)]
    clock = lambda: now[0]

    gate = PaperGate(clock=clock)
    plan = _plan(now[0])
    v = gate.evaluate(plan, data_timestamp=now[0])
    check(v.status == "PASS" and v.fingerprint == plan.fingerprint(), "pass+fingerprint")
    check(gate.consume(v, plan) == (True, "ok"), "consumo")
    check(gate.consume(v, plan)[0] is False, "replay de aprovacao bloqueado")
    check(gate.trades_today == 1 and gate.open_risk_brl == plan.risk_brl, "risco aberto")

    # mutacao: plano imutavel e fingerprint muda com qualquer campo
    try:
        plan.quantity = 2
        check(False, "imutavel")
    except Exception:
        check(True, "imutavel")
    check(replace(plan, quantity=2).fingerprint() != plan.fingerprint(), "mutacao muda hash")
    check(replace(plan, side=-1, stop_ticks=34010, target_ticks=33980).fingerprint()
          != plan.fingerprint(), "lado muda hash")

    # duplicacao de idempotencia e veredito vinculado a outro plano
    v2 = gate.evaluate(_plan(now[0]), data_timestamp=now[0])
    check(v2.status == "BLOCK" and "idempotencia_duplicada" in v2.reasons, "duplicado")
    g2 = PaperGate(clock=clock)
    va = g2.evaluate(_plan(now[0], idempotency_key="ka"), data_timestamp=now[0])
    check(g2.consume(va, _plan(now[0], idempotency_key="kb", decision_id="d2"))[0] is False,
          "fingerprint divergente")

    # expiracao de plano e de veredito (relogio injetavel)
    g3 = PaperGate(clock=clock)
    p3 = _plan(now[0], idempotency_key="k3")
    v3 = g3.evaluate(p3, data_timestamp=now[0])
    now[0] += timedelta(seconds=61)
    check(g3.consume(v3, p3) == (False, "aprovacao_expirada"), "veredito expirado")
    now[0] += timedelta(minutes=10)
    check("plano_expirado" in g3.evaluate(
        _plan(now[0] - timedelta(minutes=20), idempotency_key="k3b",
              valid_until=now[0] - timedelta(minutes=1)),
        data_timestamp=now[0]).reasons, "plano expirado")
    now[0] = datetime(2026, 12, 14, 10, 0, tzinfo=tz)

    # dados ausentes/velhos, janela, quantidade, trades, perda diaria, risco aberto
    g4 = PaperGate(clock=clock, max_trades_per_session=1)
    check("dados_ausentes" in g4.evaluate(_plan(now[0], idempotency_key="k4")).reasons, "sem dados")
    check("dados_velhos_ou_futuros" in g4.evaluate(
        _plan(now[0], idempotency_key="k5"),
        data_timestamp=now[0] - timedelta(minutes=10)).reasons, "dados velhos")
    now[0] = datetime(2026, 12, 14, 8, 0, tzinfo=tz)
    check("fora_da_janela_de_entrada" in g4.evaluate(
        _plan(now[0], idempotency_key="k6"), data_timestamp=now[0]).reasons, "janela")
    now[0] = datetime(2026, 12, 14, 10, 0, tzinfo=tz)
    check("quantidade_acima_do_limite" in g4.evaluate(
        _plan(now[0], idempotency_key="k7", quantity=2), data_timestamp=now[0]).reasons, "qty")
    g4.trades_today = 1
    check("limite_de_trades" in g4.evaluate(
        _plan(now[0], idempotency_key="k8"), data_timestamp=now[0]).reasons, "trades")
    g5 = PaperGate(clock=clock)
    g5.realized_pnl_brl = Decimal("-295")
    check("perda_diaria_mais_risco_aberto" in g5.evaluate(
        _plan(now[0], idempotency_key="k9"), data_timestamp=now[0]).reasons, "perda diaria")
    g6 = PaperGate(clock=clock)
    g6.open_risk_brl = Decimal("295")
    check("risco_aberto_acima_do_limite" in g6.evaluate(
        _plan(now[0], idempotency_key="k10"), data_timestamp=now[0]).reasons, "risco aberto")

    # short valido, WDO, stop/alvo invertidos, sem fuso
    g7 = PaperGate(clock=clock)
    short = _plan(now[0], idempotency_key="k11", side=-1,
                  stop_ticks=34010, target_ticks=33980)
    check(g7.evaluate(short, data_timestamp=now[0]).status == "PASS", "short pass")
    wdo = _plan(now[0], idempotency_key="k12", asset="WDO", contract="WDOF27",
                entry_ref_ticks=10000, stop_ticks=9990, target_ticks=10020,
                cost_brl=Decimal("2.40"))
    check(wdo.risk_brl == Decimal("57.40"), "risco WDO BRL")
    check(_plan(now[0], stop_ticks=34010).validate(), "stop long invalido")
    check(_plan(now[0].replace(tzinfo=None)).validate(), "sem fuso invalido")

    # saida sempre permitida mesmo com gate bloqueando entrada; fechar libera risco
    check(g5.can_exit(plan) is True, "saida sempre permitida")
    gate.close_position(plan, Decimal("-12"))
    check(gate.open_risk_brl == 0 and gate.realized_pnl_brl == Decimal("-12"), "fechar libera")

    # concorrencia: consumo simultaneo do mesmo veredito, um so vence
    g8 = PaperGate(clock=clock)
    p8 = _plan(now[0], idempotency_key="k13")
    v8 = g8.evaluate(p8, data_timestamp=now[0])
    results = []
    threads = [threading.Thread(target=lambda: results.append(g8.consume(v8, p8)[0]))
               for _ in range(8)]
    [t.start() for t in threads]; [t.join() for t in threads]
    check(results.count(True) == 1, "concorrencia consumo unico")
    check(len(g8.events) >= 2 and g8.events[-1]["prev"] == g8.events[-2]["hash"],
          "cadeia de eventos encadeada")
    return n


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="QuantumFlow paper gate (sem ordens reais)")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if args.self_test:
        print(f"qf_paper_gate self-test: {self_test()} testes OK")
    else:
        ap.print_help()
