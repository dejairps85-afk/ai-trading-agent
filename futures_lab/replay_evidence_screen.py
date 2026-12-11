"""Conservative, synthetic-only paired session evidence screen.

Not a prediction confidence score, a trading signal, or a promotion gate.
The sign test assumes independent blocks; that assumption is not established
by this module. Fixed parameters must be chosen before inspecting results.
"""
from decimal import Decimal
from math import comb

from .replay_strategy_compare import compare_synthetic_strategies, FLAT


def _positive_sign_p(positive, negative):
    """Exact one-sided binomial tail conditional on nonzero blocks."""
    n = positive + negative
    if not n:
        return Decimal(1)
    return Decimal(sum(comb(n, k) for k in range(positive, n + 1))) / Decimal(2 ** n)


def screen_synthetic_evidence(symbol, sessions, strategies, *, synthetic,
                              block_size=5, min_blocks=12,
                              primary_ticks=2, alpha=Decimal("0.05")):
    """Compare each candidate against flat on the same declared dates.

    Non-overlapping chronological blocks of equal session count are used
    for a directional sign test. Incomplete trailing block is excluded
    from that test and reported, not silently removed from PnL. Bonferroni
    adjusts for candidates in this call only, not earlier experiments.
    """
    if synthetic is not True:
        raise ValueError("synthetic fixtures only")
    if type(block_size) is not int or block_size < 1:
        raise ValueError("positive integer block size required")
    if type(min_blocks) is not int or min_blocks < 2:
        raise ValueError("minimum of two blocks required")
    if type(primary_ticks) is not int or primary_ticks < 1:
        raise ValueError("positive integer primary stress required")
    if not isinstance(alpha, Decimal) or not alpha.is_finite() or not 0 < alpha < 1:
        raise ValueError("alpha must be a finite Decimal between zero and one")
    report = compare_synthetic_strategies(symbol, sessions, strategies,
                                          synthetic=True,
                                          ticks_per_leg=(0, primary_ticks))
    count = len(report["sessions"])
    complete = count // block_size
    family = len(report["strategies"]) - 1
    rows = {}
    for name, candidate in report["strategies"].items():
        if name == FLAT:
            continue
        primary = candidate["scenarios"][1]
        pnl = [primary["session_net_brl"][d] for d in report["sessions"]]
        blocks = [sum(pnl[i*block_size:(i+1)*block_size], Decimal(0))
                  for i in range(complete)]
        positive = sum(v > 0 for v in blocks)
        negative = sum(v < 0 for v in blocks)
        nonzero = positive + negative
        p = _positive_sign_p(positive, negative)
        adjusted = min(Decimal(1), p * family)
        reasons = []
        if complete < min_blocks:
            reasons.append("insufficient_complete_blocks")
        if nonzero < min_blocks:
            reasons.append("insufficient_nonzero_blocks")
        if primary["net_brl"] <= 0:
            reasons.append("nonpositive_total_after_stress")
        if sum(blocks, Decimal(0)) <= 0:
            reasons.append("nonpositive_complete_block_total")
        if adjusted > alpha:
            reasons.append("adjusted_sign_test_above_alpha")
        rows[name] = {
            "positive_blocks": positive, "negative_blocks": negative,
            "zero_blocks": complete - nonzero,
            "block_pnl_brl": blocks, "raw_p": p, "adjusted_p": adjusted,
            "net_brl": primary["net_brl"], "active_sessions": candidate["active_sessions"],
            "screen_pass": not reasons, "reasons": reasons,
        }
    return {"synthetic": True, "symbol": symbol, "session_count": count,
            "block_size": block_size, "min_blocks": min_blocks,
            "complete_blocks": complete, "trailing_sessions": count % block_size,
            "primary_ticks_per_leg": primary_ticks, "alpha": alpha,
            "candidate_count": family, "candidates": rows,
            "independence_verified": False, "training_approved": False,
            "promotion_approved": False}
