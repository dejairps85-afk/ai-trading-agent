"""Deterministic cost sensitivity for synthetic, closed replay fills.

Not an execution model or a trading strategy. No external connections.
"""
from dataclasses import replace
from decimal import Decimal

from .replay_fill_audit import SPECS, audit_synthetic_fills


def stress_synthetic_fills(symbol, session_date, fills, *, synthetic,
                           ticks_per_leg=(0, 1, 2, 3)):
    """Apply explicitly hypothetical adverse ticks on each execution.

    The source ledger is unchanged. Each buy becomes more expensive and
    each sell cheaper; neither time nor quantity changes. Fees remain
    those of the underlying audit. This models neither market impact
    nor the probability of receiving a fill.
    """
    if synthetic is not True:
        raise ValueError("synthetic fixtures only")
    ticks_per_leg = tuple(ticks_per_leg)
    if (not ticks_per_leg or any(type(n) is not int or n < 0 for n in ticks_per_leg)
            or tuple(sorted(set(ticks_per_leg))) != ticks_per_leg
            or ticks_per_leg[0] != 0):
        raise ValueError("unique increasing nonnegative integer ticks starting at zero required")
    fills = tuple(fills)
    baseline = audit_synthetic_fills(symbol, session_date, fills, synthetic=True)
    tick, point_value, _ = SPECS[symbol[:3]]
    quantity = sum(trip["quantity"] for trip in baseline["round_trips"])
    scenarios = []
    for n in ticks_per_leg:
        adjusted = tuple(
            replace(fill, price=fill.price + tick * n * (1 if fill.side == "BUY" else -1))
            for fill in fills
        )
        report = audit_synthetic_fills(symbol, session_date, adjusted, synthetic=True)
        stress_cost = tick * point_value * n * 2 * quantity
        if baseline["net_brl"] - report["net_brl"] != stress_cost:
            raise ArithmeticError("stress accounting mismatch")
        scenarios.append({
            "ticks_per_leg": n,
            "additional_cost_brl": stress_cost,
            "net_brl": report["net_brl"],
            "realized_drawdown_brl": report["realized_drawdown_brl"],
            "wins": report["wins"], "losses": report["losses"], "flat": report["flat"],
        })
    return {"synthetic": True, "symbol": symbol, "session_date": baseline["session_date"],
            "round_trip_count": len(baseline["round_trips"]),
            "scenarios": scenarios}
