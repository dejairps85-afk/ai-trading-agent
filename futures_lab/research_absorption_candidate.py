"""Trade-only absorption hypotheses; no proof of passive replenishment."""
from fractions import Fraction
from .research_volume_profile import volume_profile
from .research_broker_flow import broker_flow

def absorption_candidate(trades, *, min_volume, min_coverage, min_delta_ratio,
                         min_run, max_range_ticks, max_window_ns):
    for v in (min_volume,min_run,max_window_ns):
        if type(v) is not int or v<=0:
            raise ValueError("Invalid positive threshold")
    if type(max_range_ticks) is not int or max_range_ticks<0:
        raise ValueError("Invalid range")
    for v in (min_coverage,min_delta_ratio):
        if not isinstance(v,Fraction) or not 0<v<=1:
            raise ValueError("Invalid ratio")
    rows=tuple(trades)
    profile=volume_profile((p,q,s) for t,p,q,s,a in rows)
    flow=broker_flow((t,q,s,a) for t,p,q,s,a in rows)
    duration=rows[-1][0]-rows[0][0]
    span=max(r[1] for r in rows)-min(r[1] for r in rows)
    delta_ratio=Fraction(flow["delta"],profile["total_volume"])
    candidate=None
    reason="insufficient_evidence"
    if duration>max_window_ns:
        reason="window_too_long"
    elif profile["total_volume"]<min_volume:
        reason="low_volume"
    elif profile["aggression_coverage"]<min_coverage:
        reason="low_coverage"
    elif span>max_range_ticks:
        reason="price_not_contained"
    elif delta_ratio>=min_delta_ratio and flow["longest_buy_run"]>=min_run:
        candidate="possible_sell_absorption"
        reason="buy_pressure_contained"
    elif delta_ratio<=-min_delta_ratio and flow["longest_sell_run"]>=min_run:
        candidate="possible_buy_absorption"
        reason="sell_pressure_contained"
    return dict(candidate=candidate,reason=reason,range_ticks=span,
        duration_ns=duration,delta_ratio=delta_ratio,volume=profile["total_volume"],
        book_confirmation=False,direction=None,mode="PAPER_ONLY",
        training_approved=False,live_approved=False)
