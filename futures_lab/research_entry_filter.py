"""Conservative entry veto; hypotheses are not reversal signals."""
from .umdf_absorption import detect_absorption
from .umdf_exhaustion import detect_exhaustion


def filter_entry(route, previous, current, *, symbol, previous_window,
                 current_window, min_delta, max_displacement):
    base=dict(mode="PAPER_ONLY",training_approved=False,live_approved=False)
    if route.get("mode")!="PAPER_ONLY" or route.get("symbol")!=symbol:
        raise ValueError("Route identity mismatch")
    for w in (previous_window,current_window):
        if w["symbol"]!=symbol:
            raise ValueError("Flow contract mismatch")
        if any(type(w[k]) is not int for k in
               ("start_ns","end_ns","start_ticks","end_ticks")):
            raise ValueError("Invalid flow window")
        if not 0<=w["start_ns"]<w["end_ns"] or min(w["start_ticks"],w["end_ticks"])<=0:
            raise ValueError("Invalid flow bounds")
    p,c=previous_window,current_window
    if (p["end_ns"]!=c["start_ns"] or c["end_ns"]!=route.get("observed_ns")
            or c["end_ns"]>route.get("as_of_ns",-1)):
        raise ValueError("Unaligned flow evidence")
    absorption=detect_absorption(current,start_ticks=c["start_ticks"],
        end_ticks=c["end_ticks"],min_delta=min_delta,max_displacement=max_displacement)
    exhaustion=detect_exhaustion(previous,current,
        previous_move=p["end_ticks"]-p["start_ticks"],
        current_move=c["end_ticks"]-c["start_ticks"],
        previous_duration_ns=p["end_ns"]-p["start_ns"],
        current_duration_ns=c["end_ns"]-c["start_ns"],min_delta=min_delta)
    side=route.get("direction")
    if side is not None and (type(side) is not int or side not in (-1,1)):
        raise ValueError("Invalid route direction")
    reasons=[]
    if side is None:
        reasons.append("no_route_signal")
    if "insufficient_data" in (absorption.hypothesis,exhaustion):
        reasons.append("insufficient_flow_evidence")
    if (side==1 and absorption.hypothesis=="possible_sell_absorption"
            or side==-1 and absorption.hypothesis=="possible_buy_absorption"):
        reasons.append("opposing_absorption")
    if (side==1 and exhaustion=="possible_buy_exhaustion"
            or side==-1 and exhaustion=="possible_sell_exhaustion"):
        reasons.append("directional_exhaustion")
    return dict(base,symbol=symbol,direction=None if reasons else side,
                absorption=absorption.hypothesis,exhaustion=exhaustion,
                reasons=tuple(reasons),source_authenticated=False)
