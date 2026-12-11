"""Expanding-window Q research benchmark; no automatic promotion."""
from decimal import Decimal
from .research_q_replay import replay

def walkforward(rows, *, windows, costs, symbol, policy, tick_value, risk_penalty, guard_factory=None, adaptive=False):
    rows=tuple(rows)
    windows=tuple(windows)
    costs=tuple(costs)
    if len(windows)<2 or len(costs)<2 or len(set(costs))!=len(costs):
        raise ValueError("Require multiple windows and distinct cost scenarios")
    if any(not isinstance(c,Decimal) or not c.is_finite() or c<0 for c in costs):
        raise ValueError("Invalid costs")
    previous=0
    for start,end in windows:
        if type(start) is not int or type(end) is not int or not 0<start<end or start<previous:
            raise ValueError("Overlapping or invalid holdouts")
        previous=end
    scenarios=[]
    for cost in sorted(costs):
        folds=[]
        for start,end in windows:
            result=replay(rows,symbol=symbol,split_ns=start,cutoff_ns=end,
                policy=policy,tick_value=tick_value,round_trip_cost=cost,risk_penalty=risk_penalty,
                guard=None if guard_factory is None else guard_factory(),adaptive=adaptive)
            folds.append(dict(result,start_ns=start,end_ns=end))
        scenarios.append(dict(cost=cost,folds=tuple(folds),
            net=sum((f["net"] for f in folds),Decimal(0)),
            trades=sum(f["trades"] for f in folds),
            complete=all(f["status"]=="evaluated" for f in folds),
            positive_folds=sum(f["net"]>0 for f in folds)))
    return dict(symbol=symbol,scenarios=tuple(scenarios),mode="PAPER_ONLY",
        training_approved=False,live_approved=False)
