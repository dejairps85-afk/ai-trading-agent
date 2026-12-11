"""Paired-session synthetic replay comparison, with an explicit flat reference.

Consumes artificial closed fill ledgers only. Does not generate signals,
simulate execution, fit models, or select a production candidate.
"""
from datetime import date
from decimal import Decimal
from collections.abc import Mapping

from .replay_fill_stress import stress_synthetic_fills

FLAT = "flat"


def compare_synthetic_strategies(symbol, sessions, strategies, *, synthetic,
                                 ticks_per_leg=(0, 1, 2, 3)):
    """Compare identical explicitly declared dates, including zero-trade dates.

    strategies maps name -> date -> iterable of SyntheticFill. An empty
    iterable explicitly represents no trades; a missing date is an error.
    Different symbol rollovers, market coverage, and intratrade drawdown
    are outside this synthetic protocol.
    """
    if synthetic is not True:
        raise ValueError("synthetic fixtures only")
    sessions = tuple(sessions)
    ticks_per_leg = tuple(ticks_per_leg)
    if (not sessions or any(type(d) is not date for d in sessions)
            or tuple(sorted(set(sessions))) != sessions):
        raise ValueError("unique chronological dates required")
    if not isinstance(strategies, Mapping) or not strategies:
        raise ValueError("nonempty strategy mapping required")
    if any(not isinstance(name, str) or not name.strip() or name == FLAT
           for name in strategies):
        raise ValueError("invalid strategy name or reserved flat reference")
    expected = set(sessions)
    for ledgers in strategies.values():
        if not isinstance(ledgers, Mapping) or set(ledgers) != expected:
            raise ValueError("all strategies must explicitly cover the same dates")
    candidates = dict(strategies)
    candidates[FLAT] = {d: () for d in sessions}
    reports = {}
    for name, ledgers in candidates.items():
        daily = [
            stress_synthetic_fills(symbol, d, ledgers[d], synthetic=True,
                                   ticks_per_leg=ticks_per_leg)
            for d in sessions
        ]
        scenarios = []
        for i, ticks in enumerate(ticks_per_leg):
            pnl = [report["scenarios"][i]["net_brl"] for report in daily]
            total = sum(pnl, Decimal(0))
            peak = equity = dd = Decimal(0)
            for value in pnl:
                equity += value
                peak = max(peak, equity)
                dd = max(dd, peak - equity)
            scenarios.append({
                "ticks_per_leg": ticks,
                "net_brl": total,
                "mean_session_net_brl": total / len(sessions),
                "positive_sessions": sum(v > 0 for v in pnl),
                "negative_sessions": sum(v < 0 for v in pnl),
                "flat_sessions": sum(v == 0 for v in pnl),
                "session_close_drawdown_brl": dd,
                "worst_session_brl": min(pnl),
                "session_net_brl": dict(zip((d.isoformat() for d in sessions), pnl)),
                "difference_vs_flat_brl": total,
            })
        reports[name] = {
            "round_trip_count": sum(r["round_trip_count"] for r in daily),
            "active_sessions": sum(r["round_trip_count"] > 0 for r in daily),
            "scenarios": scenarios,
        }
    return {"synthetic": True, "symbol": symbol,
            "sessions": [d.isoformat() for d in sessions],
            "reference": FLAT, "strategies": reports,
            "training_approved": False}
