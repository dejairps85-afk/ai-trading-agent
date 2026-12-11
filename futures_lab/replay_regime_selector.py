"""Synthetic-only, prior-session regime selector; no order or model APIs.

This is a prospective research rule, not a fitted classifier or a signal
confidence estimate. Regime labels are supplied by artificial fixtures,
never inferred from the same session's outcome.
"""
from collections.abc import Mapping
from datetime import date
from decimal import Decimal
from statistics import median

from .replay_strategy_compare import compare_synthetic_strategies, FLAT


def select_synthetic_by_regime(symbol, sessions, strategies, regimes, *,
                               synthetic, lookback=60, min_matches=12,
                               primary_ticks=2,
                               min_positive_fraction=Decimal("0.60")):
    """Select a ledger using strictly earlier, same-regime session outcomes.

    regimes maps date -> (observed_on, regime_name), with observed_on
    strictly earlier than the session. Date-level availability is only
    an artificial fixture contract; no real-time availability is certified.
    Prior completed session PnL is assumed available before the next date.
    The current day's ledger is evaluated only after selecting a candidate.
    Ties, inadequate history, or no qualifying candidate produce flat.
    """
    if synthetic is not True:
        raise ValueError("synthetic fixtures only")
    if (type(lookback) is not int or type(min_matches) is not int
            or min_matches < 2 or lookback < min_matches):
        raise ValueError("invalid history window")
    if type(primary_ticks) is not int or primary_ticks < 1:
        raise ValueError("positive integer primary stress required")
    if (not isinstance(min_positive_fraction, Decimal)
            or not min_positive_fraction.is_finite()
            or not Decimal("0.5") < min_positive_fraction <= 1):
        raise ValueError("invalid positive fraction")
    sessions = tuple(sessions)
    if (not sessions or any(type(d) is not date for d in sessions)
            or tuple(sorted(set(sessions))) != sessions):
        raise ValueError("unique chronological dates required")
    if not isinstance(regimes, Mapping) or set(regimes) != set(sessions):
        raise ValueError("exact regime coverage required")
    labels = []
    for day in sessions:
        item = regimes[day]
        if not isinstance(item, tuple) or len(item) != 2:
            raise ValueError("regime tuple required")
        observed_on, label = item
        if (type(observed_on) is not date or observed_on >= day
                or not isinstance(label, str) or not label.strip()):
            raise ValueError("regime must be explicitly known before session")
        labels.append(label)
    report = compare_synthetic_strategies(symbol, sessions, strategies,
                                          synthetic=True, ticks_per_leg=(0, primary_ticks))
    pnl = {name: [candidate["scenarios"][1]["session_net_brl"][d.isoformat()]
                  for d in sessions]
           for name, candidate in report["strategies"].items()}
    rows = []
    equity = peak = drawdown = Decimal(0)
    for i, day in enumerate(sessions):
        history = [j for j in range(max(0, i-lookback), i) if labels[j] == labels[i]]
        scores = {}
        for name, values in pnl.items():
            if name == FLAT or labels[i] == "unknown" or len(history) < min_matches:
                continue
            past = [values[j] for j in history]
            center = median(past)
            fraction = Decimal(sum(v > 0 for v in past)) / len(past)
            if center > 0 and sum(past) > 0 and fraction >= min_positive_fraction:
                scores[name] = center
        best = max(scores.values(), default=None)
        winners = [name for name, score in scores.items() if score == best]
        selected = winners[0] if len(winners) == 1 else FLAT
        reason = ("unknown_regime" if labels[i] == "unknown" else
                  "unique_qualifying_median" if len(winners) == 1 else
                  "tie" if winners else "insufficient_history" if len(history) < min_matches
                  else "no_qualifying_candidate")
        realized = pnl[selected][i]
        equity += realized
        peak = max(peak, equity)
        drawdown = max(drawdown, peak-equity)
        rows.append({"session": day.isoformat(), "regime": labels[i],
                     "matched_prior_sessions": len(history),
                     "prior_scores_brl": scores, "selected": selected,
                     "reason": reason, "realized_net_brl": realized})
    return {"synthetic": True, "symbol": symbol, "primary_ticks_per_leg": primary_ticks,
            "lookback": lookback, "min_matches": min_matches,
            "min_positive_fraction": min_positive_fraction, "decisions": rows,
            "net_brl": equity, "session_close_drawdown_brl": drawdown,
            "flat_selections": sum(r["selected"] == FLAT for r in rows),
            "fixed_candidate_net_brl": {name: sum(values, Decimal(0))
                                        for name, values in pnl.items()},
            "regime_provenance_verified": False, "training_approved": False,
            "promotion_approved": False}
