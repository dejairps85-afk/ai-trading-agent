"""Causal coverage audit: unresolved predictions are not zero-PnL trades."""
from fractions import Fraction
import json


def shadow_coverage(store, *, symbol, model, selection_end_ns, regime,
                    cutoff_ns, maturity_ns, min_coverage):
    if any(type(v) is not int for v in (selection_end_ns, cutoff_ns, maturity_ns)):
        raise ValueError("Integer times required")
    if not 0 <= selection_end_ns < cutoff_ns or maturity_ns <= 0:
        raise ValueError("Invalid time bounds")
    if not isinstance(min_coverage, Fraction) or not 0 < min_coverage <= 1:
        raise ValueError("Invalid coverage threshold")
    rows = store.db.execute("""
        SELECT d.decision_ns,d.features,o.observed_ns
        FROM decisions d LEFT JOIN outcomes o ON d.id=o.id
        WHERE d.symbol=? AND d.model=? AND d.decision_ns>?
        AND d.decision_ns<? AND d.direction IN (-1,1)
        """, (symbol, model, selection_end_ns, cutoff_ns))
    mature = resolved = pending = 0
    for decision_ns, payload, observed_ns in rows:
        features = json.loads(payload)
        if (features.get("kind") != "adaptive_shadow_v1"
                or features.get("regime") != regime
                or features.get("selection_end_ns") != selection_end_ns):
            continue
        if decision_ns + maturity_ns >= cutoff_ns:
            pending += 1
            continue
        mature += 1
        if observed_ns is not None and observed_ns < cutoff_ns:
            resolved += 1
    coverage = Fraction(resolved, mature) if mature else None
    return dict(mature=mature, resolved=resolved, unresolved=mature-resolved,
                pending=pending, coverage=coverage,
                coverage_passed=coverage is not None and coverage>=min_coverage,
                mode="PAPER_ONLY", training_approved=False, live_approved=False)
