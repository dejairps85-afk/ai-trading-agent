"""Fail-closed eligibility gate for experimental conditional patterns.

Evidence thresholds are research defaults, not empirically optimized settings.
No order routing, automatic promotion or guaranteed profitability.
"""
from math import isfinite

def review(pattern, *, independent_sessions=0, independent_validation=False,
           min_observations=100, min_sessions=10, min_lower_win_rate=0.55,
           min_stress_mean_brl=1.0):
    if type(min_observations) is not int or min_observations<1 or type(min_sessions) is not int or min_sessions<2:
        raise ValueError("Invalid sample thresholds")
    if not 0.5<=min_lower_win_rate<1 or not isfinite(min_stress_mean_brl) or min_stress_mean_brl<=0:
        raise ValueError("Invalid confidence or cost thresholds")
    common=[]
    n=pattern.get("n")
    if type(n) is not int or n<min_observations:common.append("insufficient_observations")
    if type(independent_sessions) is not int or independent_sessions<min_sessions:common.append("insufficient_independent_sessions")
    if independent_validation is not True:common.append("independent_validation_missing")
    if pattern.get("pattern")==["all"]:common.append("unconditional_group")
    if pattern.get("independent_sessions_verified") is not True:common.append("session_provenance_unverified")
    outcomes={}
    for side in ("buy","sell"):
        reasons=common.copy()
        wins=pattern.get(side+"_stress_positive")
        lower=pattern.get(side+"_stress_win_lower_session_aware")
        mean=pattern.get(side+"_stress_mean_brl")
        if type(n) is not int or n<=0 or type(wins) is not int or not 0<=wins<=n:
            reasons.append("stress_win_count_missing")
        if type(lower) not in (int,float) or not isfinite(lower) or not min_lower_win_rate<=lower<=1:
            reasons.append("stress_win_confidence_insufficient")
        if type(mean) not in (int,float) or not isfinite(mean) or mean<min_stress_mean_brl:
            reasons.append("stress_expectancy_insufficient")
        outcomes[side]=dict(eligible_for_research_review=not reasons,reasons=reasons)
    if all(v["eligible_for_research_review"] for v in outcomes.values()):
        for v in outcomes.values():
            v["eligible_for_research_review"]=False
            v["reasons"].append("ambiguous_direction")
    return dict(pattern=pattern.get("pattern"),n=n,sides=outcomes,
                observe_only=not any(v["eligible_for_research_review"] for v in outcomes.values()),
                order_permission=False,training_approved=False,live_approved=False,mode="PAPER_ONLY")
