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
import re
import secrets
import threading
from zoneinfo import ZoneInfo
from dataclasses import dataclass, FrozenInstanceError, replace
from datetime import datetime, time, timedelta, timezone
from decimal import Decimal

# tick: (pontos por tick, BRL por tick por contrato)
TICKS = {"WIN": (Decimal("5"), Decimal("1")), "WDO": (Decimal("0.5"), Decimal("5"))}
GATE_VERSION = "qf-paper-gate-v3"
# politica v2 (7684127868): WIN R$0,51 ida/volta, derrapagem a parte
MIN_COST_BRL = {"WIN": Decimal("0.51"), "WDO": Decimal("2.40")}
CONTRACT_RE = re.compile(r"^(WIN|WDO)[FGHJKMNQUVXZ](\d{2})$")
CONFIG_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{2,63}$")
SP_TZ = ZoneInfo("America/Sao_Paulo")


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
    data_timestamp: datetime = None  # instante dos dados vinculados ao data_hash

    def validate(self):
        errs = []
        if self.asset not in TICKS:
            errs.append("asset_invalido")
        m = CONTRACT_RE.match(self.contract or "")
        if not m or m.group(1) != self.asset or not (20 <= int(m.group(2)) <= 40):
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
            if min(self.entry_ref_ticks, self.stop_ticks, self.target_ticks) <= 0:
                errs.append("ticks_nao_positivos")
        if not _aware(self.created_at) or not _aware(self.valid_until):
            errs.append("timestamp_sem_fuso")
        elif self.valid_until <= self.created_at:
            errs.append("validade_invalida")
        try:
            datetime.strptime(self.session, "%Y-%m-%d")
        except (ValueError, TypeError):
            errs.append("sessao_invalida")
        if not isinstance(self.cost_brl, Decimal) or not self.cost_brl.is_finite() or self.cost_brl <= 0:
            errs.append("custo_invalido")
        elif self.asset in MIN_COST_BRL and self.cost_brl < MIN_COST_BRL[self.asset]:
            errs.append("custo_abaixo_minimo")
        if not (isinstance(self.data_hash, str) and len(self.data_hash) == 64
                and all(c in "0123456789abcdef" for c in self.data_hash)):
            errs.append("data_hash_invalido")
        if not isinstance(self.config_version, str) or not CONFIG_RE.match(self.config_version):
            errs.append("config_version_invalida")
        for name in ("decision_id", "idempotency_key"):
            if not getattr(self, name):
                errs.append(f"{name}_ausente")
        if not _aware(self.data_timestamp):
            errs.append("data_timestamp_sem_fuso")
        elif _aware(self.created_at) and self.data_timestamp > self.created_at:
            errs.append("data_timestamp_futuro")
        return errs

    @property
    def risk_brl(self):
        """Risco ate stop + custo + slippage nas 2 pernas (entrada e saida)."""
        tick_brl = TICKS[self.asset][1]
        ticks = abs(self.entry_ref_ticks - self.stop_ticks) + 2 * self.slippage_ticks  # entrada+saida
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
            "data_hash": self.data_hash, "data_timestamp": self.data_timestamp.astimezone(timezone.utc).isoformat() if _aware(self.data_timestamp) else None, "decision_id": self.decision_id,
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


@dataclass(frozen=True)
class Policy:
    version: str = "qf-policy-v1"
    max_daily_loss_brl: Decimal = Decimal("300")
    max_open_risk_brl: Decimal = Decimal("300")
    max_trades_per_session: int = 10
    max_quantity: int = 1
    entry_start: time = time(9, 15)
    entry_end: time = time(13, 55)
    max_data_age_seconds: int = 120
    verdict_ttl_seconds: int = 60
    flat_by: time = time(14, 0)
    def validate(self):
        errs=[]
        if not self.version: errs.append("policy_version_ausente")
        for n in ("max_daily_loss_brl","max_open_risk_brl"):
            v=getattr(self,n)
            if not isinstance(v,Decimal) or not v.is_finite() or v<=0: errs.append(n+"_invalido")
        for n in ("max_trades_per_session","max_quantity","max_data_age_seconds","verdict_ttl_seconds"):
            v=getattr(self,n)
            if type(v) is not int or v<=0: errs.append(n+"_invalido")
        if not isinstance(self.entry_start,time) or not isinstance(self.entry_end,time) or self.entry_start>=self.entry_end:
            errs.append("janela_invalida")
        if not isinstance(self.flat_by,time) or self.flat_by<=self.entry_end:
            errs.append("flat_by_invalido")
        return errs

@dataclass(frozen=True)
class Authorization:
    """Opaca: so vale se emitida e registrada por esta instancia do gate."""
    token: str
    fingerprint: str
    idempotency_key: str
    session: str
    policy_version: str
    issued_at: datetime
    expires_at: datetime

class PaperGate:
    def __init__(self, clock=None, policy=None, **kw):
        # compat: kwargs antigos viram Policy versionada
        if policy is None:
            policy = Policy(**kw) if kw else Policy()
        elif kw:
            raise ValueError("policy_e_kwargs_conflitantes")
        errs = policy.validate()
        if errs:
            raise ValueError(",".join(errs))
        self.policy = policy
        for n in ("max_daily_loss_brl","max_open_risk_brl","max_trades_per_session",
                  "max_quantity","entry_start","entry_end","max_data_age_seconds",
                  "verdict_ttl_seconds","flat_by"):
            setattr(self, n, getattr(policy, n))
        self.clock = clock or (lambda: datetime.now(SP_TZ))
        self.realized_pnl_brl = Decimal("0")
        self.trades_today = 0
        self._seen_keys = set()
        self._authorizations = {}   # token -> registro emitido (opaco)
        self._positions = {}        # position_id -> ledger
        self._lock = threading.Lock()
        self.events = []
        self._last_now = None

    @property
    def open_risk_brl(self):
        return sum((pos["risk_brl"] for pos in self._positions.values()
                    if pos["status"] == "open"), Decimal("0"))

    @open_risk_brl.setter
    def open_risk_brl(self, value):
        # compat de testes antigos: posicao sintetica de ledger
        v = Decimal(value)
        if v == 0:
            self._positions.pop("__legacy__", None)
        else:
            self._positions["__legacy__"] = {"status":"open","risk_brl":v,
                "plan":None,"pnl_brl":None,"session":None}

    def _log(self, kind, fingerprint, key, reasons=()):
        prev = self.events[-1]["hash"] if self.events else "0" * 64
        payload = {"kind": kind, "fingerprint": fingerprint,
                   "idempotency_key": key, "reasons": list(reasons),
                   "policy_version": self.policy.version, "prev": prev}
        payload["hash"] = hashlib.sha256(json.dumps(
            payload, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        self.events.append(payload)

    def _now_locked(self):
        now = self.clock()
        if not _aware(now):
            return None, "relogio_sem_fuso"
        if self._last_now is not None and now < self._last_now:
            return None, "relogio_regressivo"
        self._last_now = now
        return now, None

    def _reasons(self, plan, data_timestamp, now, check_idempotency=True):
        reasons = list(plan.validate()) if plan is not None else ["plano_ausente"]
        if plan is None or reasons:
            return reasons
        now_sp = now.astimezone(SP_TZ)
        if check_idempotency and plan.idempotency_key in self._seen_keys:
            reasons.append("idempotencia_duplicada")
        if plan.session != now_sp.date().isoformat():
            reasons.append("sessao_divergente_sao_paulo")
        if plan.created_at.astimezone(SP_TZ).date().isoformat() != plan.session:
            reasons.append("criacao_fora_da_sessao")
        if plan.created_at > now:
            reasons.append("created_at_futuro")
        if now >= plan.valid_until:
            reasons.append("plano_expirado")
        flat_by = datetime.combine(now_sp.date(), self.flat_by, tzinfo=SP_TZ)
        if now + timedelta(minutes=plan.max_hold_minutes) > flat_by:
            reasons.append("max_hold_alem_flat_by_sessao")
        if data_timestamp is None or not _aware(data_timestamp):
            reasons.append("dados_ausentes")
        elif data_timestamp != plan.data_timestamp:
            reasons.append("data_timestamp_divergente_do_hash")
        elif (now - data_timestamp).total_seconds() > self.max_data_age_seconds \
                or data_timestamp > now:
            reasons.append("dados_velhos_ou_futuros")
        if not (self.entry_start <= now_sp.time() <= self.entry_end):
            reasons.append("fora_da_janela_de_entrada")
        if plan.quantity > self.max_quantity:
            reasons.append("quantidade_acima_do_limite")
        if self.trades_today >= self.max_trades_per_session:
            reasons.append("limite_de_trades")
        if -self.realized_pnl_brl + self.open_risk_brl + plan.risk_brl \
                > self.max_daily_loss_brl:
            reasons.append("perda_diaria_mais_risco_aberto")
        if self.open_risk_brl + plan.risk_brl > self.max_open_risk_brl:
            reasons.append("risco_aberto_acima_do_limite")
        return reasons

    def evaluate(self, plan, data_timestamp=None):
        """PASS emite Authorization opaca registrada; BLOCK nao emite."""
        with self._lock:
            now, err = self._now_locked()
            if err:
                raise ValueError(err)
            reasons = self._reasons(plan, data_timestamp, now)
            fp = plan.fingerprint() if plan is not None and not plan.validate() else ""
            expires = min(plan.valid_until, now + timedelta(seconds=self.verdict_ttl_seconds)) \
                if plan is not None and _aware(plan.valid_until) else now
            verdict = Verdict(status="BLOCK" if reasons else "PASS",
                reasons=tuple(reasons), fingerprint=fp,
                idempotency_key=plan.idempotency_key if plan else "",
                issued_at=now, expires_at=expires)
            if plan is not None:
                self._seen_keys.add(plan.idempotency_key)
            auth = None
            if not reasons:
                auth = Authorization(token=secrets.token_hex(32), fingerprint=fp,
                    idempotency_key=plan.idempotency_key, session=plan.session,
                    policy_version=self.policy.version, issued_at=now, expires_at=expires)
                self._authorizations[auth.token] = {
                    "auth": auth, "plan": plan, "data_timestamp": data_timestamp,
                    "consumed": False}
            self._log("verdict", fp, verdict.idempotency_key, reasons)
            return verdict, auth

    def consume(self, authorization, plan, data_timestamp=None):
        """Revalida tudo atomicamente (TOCTOU) sob o mesmo lock do consumo."""
        with self._lock:
            now, err = self._now_locked()
            if err:
                return False, err
            if not isinstance(authorization, Authorization):
                return False, "autorizacao_nao_opaca"
            rec = self._authorizations.get(authorization.token)
            if rec is None or rec["auth"] is not authorization:
                return False, "autorizacao_nao_emitida"
            if rec["consumed"]:
                return False, "aprovacao_ja_consumida"
            if plan is None or authorization.fingerprint != plan.fingerprint() \
                    or authorization.idempotency_key != plan.idempotency_key \
                    or rec["plan"] != plan:
                return False, "fingerprint_divergente"
            if authorization.policy_version != self.policy.version:
                return False, "policy_divergente"
            if now >= authorization.expires_at:
                return False, "aprovacao_expirada"
            # revalidacao completa no instante do consumo; idempotencia ja vista
            reasons = self._reasons(plan, data_timestamp if data_timestamp is not None
                                    else rec["data_timestamp"], now,
                                    check_idempotency=False)
            if reasons:
                return False, reasons[0]
            rec["consumed"] = True
            self.trades_today += 1
            pid = plan.idempotency_key
            self._positions[pid] = {"status":"open","risk_brl":plan.risk_brl,
                "plan":plan,"pnl_brl":None,"session":plan.session,
                "quantity_open":plan.quantity,"side":plan.side,"contract":plan.contract}
            self._log("consumed", authorization.fingerprint, pid)
            return True, "ok"

    def can_exit(self, plan=None):
        return True

    def close_position(self, position_id, realized_pnl_brl, fill_ticks=None, quantity=None, side=None):
        """Ledger: fechamento idempotente, PnL Decimal finito obrigatorio."""
        pid = position_id.idempotency_key if isinstance(position_id, TradePlan) else position_id
        with self._lock:
            pos = self._positions.get(pid)
            if pos is None:
                return False, "posicao_desconhecida"
            if pos["status"] == "closed":
                return True, "ja_fechada"
            if not isinstance(realized_pnl_brl, Decimal) \
                    or not realized_pnl_brl.is_finite():
                return False, "pnl_invalido"
            plan = pos.get("plan")
            if plan is not None:
                if fill_ticks is not None and (type(fill_ticks) is not int or fill_ticks <= 0):
                    return False, "fill_invalido"
                if side is not None and side != -plan.side:
                    return False, "saida_mesmo_lado_reversao"
                qty = plan.quantity if quantity is None else quantity
                if type(qty) is not int or qty <= 0 or qty > pos.get("quantity_open", plan.quantity):
                    return False, "quantidade_saida_invalida"
                pos["quantity_open"] = pos.get("quantity_open", plan.quantity) - qty
                pos["risk_brl"] = plan.risk_brl * Decimal(pos["quantity_open"]) / Decimal(plan.quantity)
                if pos["quantity_open"] > 0:
                    self.realized_pnl_brl += realized_pnl_brl
                    self._log("partial_close", plan.fingerprint(), pid)
                    return True, "parcial"
            pos["status"] = "closed"
            pos["pnl_brl"] = realized_pnl_brl
            self.realized_pnl_brl += realized_pnl_brl
            self._log("closed", pos["plan"].fingerprint() if pos["plan"] else "", pid)
            return True, "ok"

def _plan(now, **kw):
    base = dict(asset="WIN", contract="WINZ26", side=1, quantity=1,
                entry_ref_ticks=34000, stop_ticks=33990, target_ticks=34020,
                max_hold_minutes=3, created_at=now,
                valid_until=now + timedelta(minutes=5), session="2026-12-14",
                config_version="qf019-frozen", cost_brl=Decimal("1"),
                slippage_ticks=1, data_hash="a" * 64, data_timestamp=now, decision_id="d1",
                idempotency_key="k1")
    base.update(kw)
    return TradePlan(**base)


def self_test():
    n = 0
    def check(cond, label):
        nonlocal n
        if not cond:
            raise AssertionError(label)
        n += 1
    tz = timezone(timedelta(hours=-3))
    now = [datetime(2026, 12, 14, 10, 0, tzinfo=tz)]
    clock = lambda: now[0]

    gate = PaperGate(clock=clock)
    plan = _plan(now[0])
    v, v_auth = gate.evaluate(plan, data_timestamp=now[0])
    check(v.status == "PASS" and v.fingerprint == plan.fingerprint(), "pass+fingerprint")
    check(gate.consume(v_auth, plan) == (True, "ok"), "consumo")
    check(gate.consume(v_auth, plan)[0] is False, "replay de aprovacao bloqueado")
    check(gate.trades_today == 1 and gate.open_risk_brl == plan.risk_brl, "risco aberto")

    # mutacao: plano imutavel e fingerprint muda com qualquer campo
    try:
        plan.quantity = 2
        check(False, "imutavel")
    except FrozenInstanceError:
        check(True, "imutavel")
    check(replace(plan, quantity=2).fingerprint() != plan.fingerprint(), "mutacao muda hash")
    check(replace(plan, side=-1, stop_ticks=34010, target_ticks=33980).fingerprint()
          != plan.fingerprint(), "lado muda hash")

    # duplicacao de idempotencia e veredito vinculado a outro plano
    v2, v2_auth = gate.evaluate(_plan(now[0]), data_timestamp=now[0])
    check(v2.status == "BLOCK" and "idempotencia_duplicada" in v2.reasons, "duplicado")
    g2 = PaperGate(clock=clock)
    va, va_auth = g2.evaluate(_plan(now[0], idempotency_key="ka"), data_timestamp=now[0])
    check(g2.consume(va_auth, _plan(now[0], idempotency_key="kb", decision_id="d2"))[0] is False,
          "fingerprint divergente")

    # expiracao de plano e de veredito (relogio injetavel)
    g3 = PaperGate(clock=clock)
    p3 = _plan(now[0], idempotency_key="k3")
    v3, v3_auth = g3.evaluate(p3, data_timestamp=now[0])
    now[0] += timedelta(seconds=61)
    check(g3.consume(v3_auth, p3) == (False, "aprovacao_expirada"), "veredito expirado")
    now[0] += timedelta(minutes=10)
    check("plano_expirado" in g3.evaluate(
        _plan(now[0] - timedelta(minutes=20), idempotency_key="k3b",
              valid_until=now[0] - timedelta(minutes=1)),
        data_timestamp=now[0])[0].reasons, "plano expirado")
    now[0] = datetime(2026, 12, 14, 10, 0, tzinfo=tz)

    # dados ausentes/velhos, janela, quantidade, trades, perda diaria, risco aberto
    g4 = PaperGate(clock=clock, max_trades_per_session=1)
    check("dados_ausentes" in g4.evaluate(_plan(now[0], idempotency_key="k4"))[0].reasons, "sem dados")
    check("dados_velhos_ou_futuros" in g4.evaluate(
        _plan(now[0], idempotency_key="k5", data_timestamp=now[0]-timedelta(minutes=10)),
        data_timestamp=now[0] - timedelta(minutes=10))[0].reasons, "dados velhos")
    now[0] = datetime(2026, 12, 14, 8, 0, tzinfo=tz)
    check("fora_da_janela_de_entrada" in PaperGate(clock=clock).evaluate(
        _plan(now[0], idempotency_key="k6"), data_timestamp=now[0])[0].reasons, "janela")
    now[0] = datetime(2026, 12, 14, 10, 0, tzinfo=tz)
    check("quantidade_acima_do_limite" in g4.evaluate(
        _plan(now[0], idempotency_key="k7", quantity=2), data_timestamp=now[0])[0].reasons, "qty")
    g4.trades_today = 1
    check("limite_de_trades" in g4.evaluate(
        _plan(now[0], idempotency_key="k8"), data_timestamp=now[0])[0].reasons, "trades")
    g5 = PaperGate(clock=clock)
    g5.realized_pnl_brl = Decimal("-295")
    check("perda_diaria_mais_risco_aberto" in g5.evaluate(
        _plan(now[0], idempotency_key="k9"), data_timestamp=now[0])[0].reasons, "perda diaria")
    g6 = PaperGate(clock=clock)
    g6.open_risk_brl = Decimal("295")
    check("risco_aberto_acima_do_limite" in g6.evaluate(
        _plan(now[0], idempotency_key="k10"), data_timestamp=now[0])[0].reasons, "risco aberto")

    # short valido, WDO, stop/alvo invertidos, sem fuso
    g7 = PaperGate(clock=clock)
    short = _plan(now[0], idempotency_key="k11", side=-1,
                  stop_ticks=34010, target_ticks=33980)
    check(g7.evaluate(short, data_timestamp=now[0])[0].status == "PASS", "short pass")
    wdo = _plan(now[0], idempotency_key="k12", asset="WDO", contract="WDOF27",
                entry_ref_ticks=10000, stop_ticks=9990, target_ticks=10020,
                cost_brl=Decimal("2.40"))
    check(wdo.risk_brl == Decimal("62.40"), "risco WDO BRL 2x slippage")
    check(_plan(now[0]).risk_brl == Decimal("13"), "risco WIN long 2x slippage")
    check(short.risk_brl == Decimal("13"), "risco WIN short 2x slippage")
    check(replace(wdo, side=-1, stop_ticks=10010, target_ticks=9980).risk_brl == Decimal("62.40"), "risco WDO short 2x slippage")
    check(_plan(now[0], stop_ticks=34010).validate(), "stop long invalido")
    check(_plan(now[0].replace(tzinfo=None)).validate(), "sem fuso invalido")

    # saida sempre permitida mesmo com gate bloqueando entrada; fechar libera risco
    check(g5.can_exit(plan) is True, "saida sempre permitida")
    check(gate.close_position(plan, Decimal("-12")) == (True, "ok"), "close ok")
    check(gate.open_risk_brl == 0 and gate.realized_pnl_brl == Decimal("-12"), "fechar libera")

    # concorrencia: consumo simultaneo do mesmo veredito, um so vence
    g8 = PaperGate(clock=clock)
    p8 = _plan(now[0], idempotency_key="k13")
    v8, v8_auth = g8.evaluate(p8, data_timestamp=now[0])
    results = []
    threads = [threading.Thread(target=lambda: results.append(g8.consume(v8_auth, p8)[0]))
               for _ in range(8)]
    [t.start() for t in threads]; [t.join() for t in threads]
    check(results.count(True) == 1, "concorrencia consumo unico")
    check(len(g8.events) >= 2 and g8.events[-1]["prev"] == g8.events[-2]["hash"],
          "cadeia de eventos encadeada")
# --- contraexemplos auditoria 7681251552 ---
    # autorizacao forjada/copiada nao emitida; Verdict PASS solto nao consome
    gf = PaperGate(clock=clock)
    pf = _plan(now[0], idempotency_key="kf")
    vf, af = gf.evaluate(pf, data_timestamp=now[0])
    forged = Authorization(token="f"*64, fingerprint=pf.fingerprint(),
        idempotency_key="kf", session=pf.session, policy_version=gf.policy.version,
        issued_at=now[0], expires_at=now[0]+timedelta(minutes=1))
    check(gf.consume(forged, pf) == (False, "autorizacao_nao_emitida"), "forjada")
    check(gf.consume(vf, pf)[0] is False, "verdict solto nao consome")
    copied = Authorization(token=af.token, fingerprint=af.fingerprint,
        idempotency_key=af.idempotency_key, session=af.session,
        policy_version=af.policy_version, issued_at=af.issued_at, expires_at=af.expires_at)
    check(gf.consume(copied, pf) == (False, "autorizacao_nao_emitida"), "copia nao emitida")
    # TOCTOU: estado muda entre evaluate e consume -> revalida e nao consome
    gf.realized_pnl_brl = Decimal("-295")
    check(gf.consume(af, pf)[0] is False, "toctou perda diaria")
    gf.realized_pnl_brl = Decimal("0")
    check(gf.consume(af, pf, data_timestamp=now[0]-timedelta(minutes=10))[0] is False,
          "toctou dados velhos")
    check(gf.consume(af, pf) == (True, "ok"), "toctou nao queimou autorizacao")
    # ledger: close idempotente, PnL nao finito/tipo errado, desconhecida
    check(gf.close_position("kf", Decimal("NaN")) == (False, "pnl_invalido"), "pnl nan")
    check(gf.close_position("kf", Decimal("Infinity"))[0] is False, "pnl inf")
    check(gf.close_position("kf", -12.0)[0] is False, "pnl float")
    check(gf.close_position("kf", Decimal("-12")) == (True, "ok"), "close ledger")
    check(gf.close_position("kf", Decimal("-12")) == (True, "ja_fechada"), "close idempotente")
    check(gf.realized_pnl_brl == Decimal("-12") and gf.open_risk_brl == 0, "ledger sem dupla contagem")
    check(gf.close_position("nada", Decimal("1"))[0] is False, "posicao desconhecida")
    # fuso America/Sao_Paulo: relogio UTC 13:00 = 10:00 SP dentro da janela
    now_utc = [datetime(2026, 12, 14, 13, 0, tzinfo=timezone.utc)]
    gu = PaperGate(clock=lambda: now_utc[0])
    pu = _plan(now_utc[0], idempotency_key="ku")
    check(gu.evaluate(pu, data_timestamp=now_utc[0])[0].status == "PASS", "janela em SP")
    now_utc[0] = datetime(2026, 12, 14, 11, 0, tzinfo=timezone.utc)  # 08:00 SP
    check("fora_da_janela_de_entrada" in PaperGate(clock=lambda: now_utc[0]).evaluate(
        _plan(now_utc[0], idempotency_key="ku2"), data_timestamp=now_utc[0])[0].reasons,
        "fora janela SP")
    now_utc[0] = datetime(2026, 12, 15, 1, 0, tzinfo=timezone.utc)  # 14/12 22:00 SP
    check("sessao_divergente_sao_paulo" in PaperGate(clock=lambda: now_utc[0]).evaluate(
        _plan(now_utc[0], idempotency_key="ku3", session="2026-12-15"),
        data_timestamp=now_utc[0])[0].reasons, "sessao SP nao UTC")
    # politica versionada e validada; custo>0; ticks positivos
    check(Policy().version and not Policy().validate(), "policy versionada")
    for bad in (Policy(version=""), Policy(max_daily_loss_brl=Decimal("0")),
                Policy(max_quantity=0), Policy(entry_start=time(14,0), entry_end=time(9,0))):
        try:
            PaperGate(clock=clock, policy=bad); check(False, "policy invalida")
        except ValueError:
            check(True, "policy invalida")
    check("custo_invalido" in _plan(now[0], cost_brl=Decimal("0")).validate(), "custo zero")
    check("custo_invalido" in _plan(now[0], cost_brl=Decimal("-1")).validate(), "custo negativo")
    check("ticks_nao_positivos" in _plan(now[0], entry_ref_ticks=0, stop_ticks=-10,
          target_ticks=10).validate(), "ticks nao positivos")
    # --- auditoria 7681297922 ---
    import unittest
    # relogio regressivo dentro do lock + created_at futuro
    gr = PaperGate(clock=clock)
    pr = _plan(now[0], idempotency_key="kr")
    check(gr.evaluate(pr, data_timestamp=now[0])[0].status=="PASS","relogio base")
    now[0] -= timedelta(seconds=1)
    try:
        gr.evaluate(_plan(now[0], idempotency_key="kr2"), data_timestamp=now[0]); check(False,"regressivo")
    except ValueError as e:
        check("relogio_regressivo" in str(e),"relogio regressivo")
    now[0] = datetime(2026,12,14,10,0,tzinfo=tz)
    check("created_at_futuro" in PaperGate(clock=clock).evaluate(
        _plan(now[0]+timedelta(minutes=1), idempotency_key="kf2", data_timestamp=now[0]),
        data_timestamp=now[0])[0].reasons,"created_at futuro")
    # data_timestamp vinculado ao hash
    check("data_timestamp_divergente_do_hash" in PaperGate(clock=clock).evaluate(
        _plan(now[0], idempotency_key="kd"), data_timestamp=now[0]-timedelta(seconds=1))[0].reasons,"data ts divergente")
    check(replace(_plan(now[0]), data_timestamp=now[0]-timedelta(seconds=1)).fingerprint()!=_plan(now[0]).fingerprint(),"data ts no fingerprint")
    # config/custo minimo/contrato
    check("config_version_invalida" in _plan(now[0], config_version="!!").validate(),"config invalida")
    check("custo_abaixo_minimo" not in _plan(now[0], cost_brl=Decimal("0.51")).validate(),"custo WIN 0.51 politica v2 ok")
    check("custo_abaixo_minimo" in _plan(now[0], cost_brl=Decimal("0.50")).validate(),"custo WIN abaixo 0.51")
    check("custo_abaixo_minimo" in _plan(now[0], asset="WDO", contract="WDOF27", cost_brl=Decimal("1")).validate(),"custo WDO minimo")
    for badc in ("WINZ99","WIN26","XXXX26","WDOZ26"):
        check("contrato_invalido" in _plan(now[0], contract=badc).validate(),f"contrato {badc}")
    # max_hold flat-by: 13:55 + 10min > 14:00
    now[0]=datetime(2026,12,14,13,55,tzinfo=tz)
    check("max_hold_alem_flat_by_sessao" in PaperGate(clock=clock).evaluate(
        _plan(now[0], idempotency_key="kh", max_hold_minutes=10), data_timestamp=now[0])[0].reasons,"flat-by")
    now[0]=datetime(2026,12,14,10,0,tzinfo=tz)
    # close fill/qty/side sem reversao (posicao WIN+WDO risco somado)
    gc = PaperGate(clock=clock, policy=Policy(max_quantity=2, max_open_risk_brl=Decimal("1000"), max_daily_loss_brl=Decimal("1000")))
    pw=_plan(now[0], idempotency_key="kw", quantity=2)
    vw,aw=gc.evaluate(pw, data_timestamp=now[0]); check(gc.consume(aw,pw)==(True,"ok"),"abre WIN")
    pd=_plan(now[0], idempotency_key="kwd", asset="WDO", contract="WDOF27", entry_ref_ticks=10000, stop_ticks=9990, target_ticks=10020, cost_brl=Decimal("2.40"))
    vd,ad=gc.evaluate(pd, data_timestamp=now[0]); check(gc.consume(ad,pd)==(True,"ok"),"abre WDO")
    check(gc.open_risk_brl==pw.risk_brl+pd.risk_brl,"risco WIN+WDO somado")
    check(gc.close_position("kw", Decimal("1"), fill_ticks=34010, quantity=1, side=1)==(False,"saida_mesmo_lado_reversao"),"reversao bloqueada")
    check(gc.close_position("kw", Decimal("1"), fill_ticks=0, quantity=1, side=-1)[0] is False,"fill invalido")
    check(gc.close_position("kw", Decimal("1"), fill_ticks=34010, quantity=3, side=-1)[0] is False,"qty saida excede")
    check(gc.close_position("kw", Decimal("5"), fill_ticks=34010, quantity=1, side=-1)==(True,"parcial"),"close parcial")
    check(gc.close_position("kw", Decimal("5"), fill_ticks=34010, quantity=1, side=-1)==(True,"ok"),"close resto")
    # unittest concorrencia planos distintos max_trades=1: so um consome
    class ConcurrencyTest(unittest.TestCase):
        def test_distinct_plans_one_trade(self):
            g=PaperGate(clock=clock, max_trades_per_session=1)
            auths=[]
            for i in range(8):
                pl=_plan(now[0], idempotency_key=f"kc{i}", decision_id=f"dc{i}")
                v,a=g.evaluate(pl, data_timestamp=now[0]); auths.append((a,pl))
            res=[]
            ts=[threading.Thread(target=lambda ap=ap: res.append(g.consume(ap[0],ap[1])[0])) for ap in auths]
            [t.start() for t in ts]; [t.join() for t in ts]
            self.assertEqual(res.count(True),1); self.assertEqual(g.trades_today,1)
    suite=unittest.TestLoader().loadTestsFromTestCase(ConcurrencyTest)
    result=unittest.TextTestRunner(verbosity=0).run(suite)
    check(result.wasSuccessful(),"unittest concorrencia planos distintos")
    return n



if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="QuantumFlow paper gate (sem ordens reais)")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if args.self_test:
        print(f"qf_paper_gate self-test: {self_test()} testes OK")
    else:
        ap.print_help()
