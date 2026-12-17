"""Isolated per-symbol feed supervisor (research only, not wired live).

A stale symbol suspends only the models that depend on it. Independent
models (e.g. mini) keep running prospectively when their own inputs,
cutoff and freshness are valid. No imputation, no feature/model change:
this layer only gates. Global failures (account, clock, connection)
remain fail-closed for every model. A symbol watermark is per-symbol
state and never blocks a model that does not depend on that symbol.
Recovery requires proven coverage plus a full warmup of consecutive
valid checks; any stale check resets the warmup. Warmup credit needs
new, causal, monotonically progressing coverage evidence per symbol:
re-querying the same coverage window never counts, however far the
query clock advances. Missing evidence or a global failure interrupts
the warmup and earns no credit.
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
    observed_msc: int        # observation timestamp (UTC epoch ms)
    fresh: bool              # own inputs within freshness at cutoff
    coverage_proven: bool    # documented coverage proof up to cutoff
    reason: str = ""
    coverage_until_msc: int = None  # UTC epoch ms, no later than observation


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
    max_coverage_until_msc: int = None  # highest watermark ever seen
    last_observed_msc: int = None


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
        now_msc, or coverage ending after its observation, is refused
        for that symbol. All timestamps share the same UTC epoch.
        """
        gfail = global_health.failure()
        # Absence of evidence interrupts any warmup in progress.
        for symbol, st in self._symbols.items():
            if symbol not in health and st.status is SymbolStatus.RECOVERING:
                st.status, st.warmup_ok = SymbolStatus.STALE, 0
                st.last_reason = "health_evidence_absent"
        # Update per-symbol state from causal evidence only.
        for symbol, h in health.items():
            st = self._state(symbol)
            if h.observed_msc > now_msc:
                st.status, st.warmup_ok = SymbolStatus.STALE, 0
                st.last_reason = "future_health_evidence"
                continue
            # A reported endpoint is not a watermark without proof.
            cov = h.coverage_until_msc if h.coverage_proven else None
            if cov is not None and cov > h.observed_msc:
                st.status, st.warmup_ok = SymbolStatus.STALE, 0
                st.last_reason = "future_coverage_evidence"
                continue
            regressed = (
                cov is not None and st.max_coverage_until_msc is not None
                and cov < st.max_coverage_until_msc) or (
                st.last_observed_msc is not None
                and h.observed_msc < st.last_observed_msc)
            progressing = (
                cov is not None
                and (st.max_coverage_until_msc is None
                     or cov > st.max_coverage_until_msc))
            # Record the watermark even when no credit is earned (global
            # failure), so the same window cannot be replayed afterwards.
            if cov is not None and (st.max_coverage_until_msc is None
                                    or cov > st.max_coverage_until_msc):
                st.max_coverage_until_msc = cov
            if st.last_observed_msc is None or \
                    h.observed_msc > st.last_observed_msc:
                st.last_observed_msc = h.observed_msc
            valid = h.fresh and h.coverage_proven and cov is not None
            if regressed:
                st.status, st.warmup_ok = SymbolStatus.STALE, 0
                st.last_reason = "coverage_regression"
                continue
            if not valid:
                if h.fresh and h.coverage_proven:
                    reason = "coverage_progress_missing"
                else:
                    reason = h.reason or ("stale_feed" if not h.fresh
                                          else "coverage_not_proven")
                if st.status is not SymbolStatus.STALE:
                    self.events.append((now_msc, symbol, "stale", reason))
                st.status, st.warmup_ok, st.last_reason = (
                    SymbolStatus.STALE, 0, reason)
            elif gfail:
                # No credit while account/clock/connection are invalid;
                # a warmup in progress is interrupted.
                if st.status is not SymbolStatus.ACTIVE:
                    st.status, st.warmup_ok = SymbolStatus.STALE, 0
                    st.last_reason = "warmup_interrupted_global_failure"
            elif st.status is SymbolStatus.ACTIVE:
                st.last_reason = ""
            elif not progressing:
                # Same coverage window re-queried: never counts, even
                # if the query clock advanced.
                st.status = SymbolStatus.RECOVERING
                st.last_reason = "coverage_not_progressing warmup %d/%d" % (
                    st.warmup_ok, self.warmup_checks)
            else:
                # Recovering: distinct progressing windows only.
                st.status = SymbolStatus.RECOVERING
                st.warmup_ok += 1
                st.last_reason = "warmup %d/%d" % (st.warmup_ok,
                                                   self.warmup_checks)
                if st.warmup_ok >= self.warmup_checks:
                    st.status, st.warmup_ok, st.last_reason = (
                        SymbolStatus.ACTIVE, 0, "")
                    self.events.append((now_msc, symbol, "recovered", ""))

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
