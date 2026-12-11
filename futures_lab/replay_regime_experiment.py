"""End-to-end synthetic replay experiment, with prior-session context only."""
from collections.abc import Mapping

from .replay_regime_detector import detect_synthetic_regimes
from .replay_regime_selector import select_synthetic_by_regime
from .replay_strategy_compare import compare_synthetic_strategies, FLAT

ADAPTIVE = "adaptive"


def run_synthetic_regime_experiment(symbol, sessions, observations, strategies, *,
                                    synthetic, baseline_days=10, lookback=60,
                                    min_matches=12, primary_ticks=2):
    """Use first session only as detector context; evaluate all later dates.

    Strategy ledgers must cover every target date, including zero-trade
    dates. Selection uses past outcomes at the primary stress setting.
    All stress scenarios evaluate those same decisions, not reselected
    alternatives. No fitting, promotion, or real execution.
    """
    if synthetic is not True:
        raise ValueError("synthetic fixtures only")
    sessions = tuple(sessions)
    if len(sessions) < 2:
        raise ValueError("context and at least one target date required")
    if type(primary_ticks) is not int or primary_ticks < 1:
        raise ValueError("positive primary stress required")
    detector = detect_synthetic_regimes(symbol, sessions, observations,
                                        synthetic=True, baseline_days=baseline_days)
    targets = sessions[1:]
    if not isinstance(strategies, Mapping) or not strategies or ADAPTIVE in strategies:
        raise ValueError("nonempty strategies without reserved adaptive name required")
    if any(not isinstance(ledger, Mapping) or set(ledger) != set(targets)
           for ledger in strategies.values()):
        raise ValueError("exact target coverage required")
    # Materialize once, preserving iterators for every subsequent comparison.
    fixed = {name: {d: tuple(ledger[d]) for d in targets}
             for name, ledger in strategies.items()}
    selection = select_synthetic_by_regime(
        symbol, targets, fixed, detector["regimes"], synthetic=True,
        lookback=lookback, min_matches=min_matches, primary_ticks=primary_ticks)
    adaptive = {d: (() if row["selected"] == FLAT else fixed[row["selected"]][d])
                for d, row in zip(targets, selection["decisions"])}
    ticks = tuple(sorted({0, 1, 2, 3, primary_ticks}))
    comparison = compare_synthetic_strategies(
        symbol, targets, {**fixed, ADAPTIVE: adaptive}, synthetic=True,
        ticks_per_leg=ticks)
    primary = next(s for s in comparison["strategies"][ADAPTIVE]["scenarios"]
                   if s["ticks_per_leg"] == primary_ticks)
    if primary["net_brl"] != selection["net_brl"]:
        raise ArithmeticError("adaptive primary accounting mismatch")
    if any(primary["session_net_brl"][r["session"]] != r["realized_net_brl"]
           for r in selection["decisions"]):
        raise ArithmeticError("adaptive daily accounting mismatch")
    return {"synthetic": True, "symbol": symbol,
            "context_session": sessions[0].isoformat(),
            "target_sessions": [d.isoformat() for d in targets],
            "detector": detector, "selection": selection,
            "comparison": comparison, "training_approved": False,
            "promotion_approved": False}
