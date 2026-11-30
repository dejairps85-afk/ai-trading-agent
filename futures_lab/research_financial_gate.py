"""Predeclared financial screening of paper stress reports; never authorizes trading."""
from dataclasses import dataclass
from decimal import Decimal

@dataclass(frozen=True)
class FinancialPolicy:
    min_trades: int
    max_drawdown: Decimal
    min_profit_factor: Decimal

def qualify_financial(stress, *, policy, required_scenarios):
    if type(policy.min_trades) is not int or policy.min_trades < 1:
        raise ValueError("Invalid minimum trades")
    for value in (policy.max_drawdown, policy.min_profit_factor):
        if not isinstance(value, Decimal) or not value.is_finite() or value <= 0:
            raise ValueError("Invalid financial threshold")
    if policy.min_profit_factor < 1:
        raise ValueError("Profit factor must be at least one")
    names = tuple(required_scenarios)
    if len(names) < 2 or any(not isinstance(n,str) or not n.strip() for n in names) or len(set(names)) != len(names):
        raise ValueError("Require distinct baseline and stress scenarios")
    if stress["mode"] != "PAPER_ONLY" or stress["training_approved"] is not False:
        raise ValueError("Paper-only stress report required")
    reports = stress["scenarios"]
    if set(reports) != set(names):
        raise ValueError("Scenario mismatch")
    reasons = {}
    for name in names:
        r = reports[name]
        if r["mode"] != "PAPER_ONLY" or r["training_approved"] is not False:
            raise ValueError("Invalid scenario mode")
        p = r["performance"]
        failures = []
        if r["unresolved_position"]:
            failures.append("unresolved_position")
        if r["halt"]:
            failures.append("risk_halt")
        if p is None or p.trades < policy.min_trades:
            failures.append("insufficient_trades")
        if p is None or p.net <= 0 or p.expectancy <= 0:
            failures.append("nonpositive_expectancy")
        if p is not None:
            if p.max_drawdown > policy.max_drawdown:
                failures.append("drawdown_limit")
            if p.profit_factor is None or p.profit_factor < policy.min_profit_factor:
                failures.append("profit_factor_unverified_or_low")
        reasons[name] = tuple(failures)
    return dict(screen_passed=not any(reasons.values()), reasons=reasons,
                mode="PAPER_ONLY", training_approved=False, live_approved=False)
