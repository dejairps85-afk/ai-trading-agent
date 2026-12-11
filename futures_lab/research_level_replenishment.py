"""Observed level transitions, not hidden order identification."""
from fractions import Fraction

def level_replenishment(rows, *, min_cycles, min_executed):
    if any(type(v) is not int or v<=0 for v in (min_cycles,min_executed)):
        raise ValueError("Invalid thresholds")
    cycles=executed=added_lower_bound=unexplained_reduction=0
    previous=None
    count=0
    for timestamp,before,after,traded in rows:
        if any(type(v) is not int or v<0 for v in (timestamp,before,after,traded)):
            raise ValueError("Invalid transition")
        if previous is not None and (timestamp<=previous[0] or before!=previous[1]):
            raise ValueError("Discontinuous level observations")
        previous=(timestamp,after)
        count+=1
        net=after-before+traded
        added_lower_bound+=max(0,net)
        unexplained_reduction+=max(0,-net)
        executed+=traded
        if traded>0 and before>0 and after>=before:
            cycles+=1
    if not count:
        raise ValueError("Empty observations")
    return dict(transitions=count,executed=executed,replenishment_cycles=cycles,
        additions_lower_bound=added_lower_bound,
        unexplained_reduction_lower_bound=unexplained_reduction,
        possible_replenishment=cycles>=min_cycles and executed>=min_executed,
        iceberg_confirmed=False,direction=None,mode="PAPER_ONLY",
        training_approved=False,live_approved=False)
