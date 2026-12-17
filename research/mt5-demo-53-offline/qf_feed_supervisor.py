"""Isolated per-symbol feed supervisor (research only, not wired live).

A stale symbol suspends only the models that depend on it. Independent
models (e.g. mini) keep running prospectively when their own inputs,
cutoff and freshness are valid. No imputation, no feature/model change:
this layer only gates. Global failures (account, clock, connection)
remain fail-closed for every model. A symbol watermark is per-symbol
state and never blocks a model that does not depend on that symbol.
Recovery requires proven coverage plus a full warmup of consecutive
valid checks; any stale check resets the warmup.
"""
from dataclasses import dataclass, field
from enum import Enum


class SymbolStatus(Enum):
    ACTIVE = "active"
    STALE = "stale"
    RECOVERING = "recovering"


@dataclass(frozen=True)
class ModelSpec:
    name: str
    depends_on: tuple  # symbols whose feed this model consumes


@dataclass(frozen=True)
class SymbolHealth:
    symbol: str
    observed_msc: int        # when this health evidence was observed
    fresh: bool              # own inputs within freshness at cutoff
    coverage_proven: bool    # documented coverage proof up to cutoff
    reason: str = ""


@dataclass(frozen=True)
class GlobalHealth:
    account_ok: bool = True
    clock_ok: bool = True
    connection_ok: bool = True

    def failure(self):
        if not self.account_ok:
            return "global_account_failure"
        if not self.clock_ok:
            return "global_clock_failure"
        if not self.connection_ok:
            return "global_connection_failure"
        return None


@dataclass
class ModelDecision:
    model: str
    allowed: bool
    reason: str
    suspended_by: tuple = ()


@dataclass
class _SymbolState:
    status: SymbolStatus = SymbolStatus.ACTIVE
    warmup_ok: int = 0
    last_reason: str = ""


class FeedSupervisor:
    def __init__(self, models, warmup_checks=3):
        if warmup_checks < 1:
            raise ValueError("warmup_checks must be >= 1")
        self.models = list(models)
        self.warmup_checks = warmup_checks
        self._symbols = {}
        self.metrics = {m.name: {"allowed": 0, "suspended": 0,
                                 "by_reason": {}} for m in self.models}
        self.events = []

    def _state(self, symbol):
        return self._symbols.setdefault(symbol, _SymbolState())

    def symbol_status(self, symbol):
        return self._state(symbol).status

    def evaluate(self, now_msc, health, global_health=GlobalHealth()):
        """Causal gate decision at now_msc.

        health: dict symbol -> SymbolHealth. Evidence observed after
        now_msc is future data and is refused for that symbol.
        """
        # Update per-symbol state from causal evidence only.
        for symbol, h in health.items():
            st = self._state(symbol)
            if h.observed_msc > now_msc:
                st.status, st.warmup_ok = SymbolStatus.STALE, 0
                st.last_reason = "future_health_evidence"
                continue
            valid = h.fresh and h.coverage_proven
            if not valid:
                reason = h.reason or ("stale_feed" if not h.fresh
                                      else "coverage_not_proven")
                if st.status is not SymbolStatus.STALE:
                    self.events.append((now_msc, symbol, "stale", reason))
                st.status, st.warmup_ok, st.last_reason = (
                    SymbolStatus.STALE, 0, reason)
            elif st.status is SymbolStatus.ACTIVE:
                st.last_reason = ""
            else:
                # Recovering: need coverage + full consecutive warmup.
                st.status = SymbolStatus.RECOVERING
                st.warmup_ok += 1
                st.last_reason = "warmup %d/%d" % (st.warmup_ok,
                                                   self.warmup_checks)
                if st.warmup_ok >= self.warmup_checks:
                    st.status, st.warmup_ok, st.last_reason = (
                        SymbolStatus.ACTIVE, 0, "")
                    self.events.append((now_msc, symbol, "recovered", ""))

        gfail = global_health.failure()
        decisions = []
        for m in self.models:
            if gfail:
                d = ModelDecision(m.name, False, gfail)
            else:
                blocked = tuple(
                    s for s in m.depends_on
                    if s not in health
                    or self._state(s).status is not SymbolStatus.ACTIVE)
                if blocked:
                    reasons = ";".join(
                        "%s:%s" % (s, self._state(s).last_reason
                                   or "no_health_evidence")
                        for s in blocked)
                    d = ModelDecision(m.name, False,
                                      "dependency_suspended:" + reasons,
                                      blocked)
                else:
                    d = ModelDecision(m.name, True, "ok")
            met = self.metrics[m.name]
            met["allowed" if d.allowed else "suspended"] += 1
            key = d.reason.split(":")[0]
            met["by_reason"][key] = met["by_reason"].get(key, 0) + 1
            decisions.append(d)
        return decisions
