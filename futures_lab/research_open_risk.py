"""Retrospective open-position risk estimate, not an enforced stop."""
from decimal import Decimal
from .research_execution import round_trip

def adverse_excursion(quotes,*,symbol,side,entry,exit,quantity,tick_value,fee_per_side,slippage_ticks):
    if entry[0]>=exit[0] or side not in ("buy","sell"):
        raise ValueError("Invalid position")
    worst=Decimal(0)
    previous=-1
    observed=set()
    for q in quotes:
        if q.symbol!=symbol or type(q.timestamp_ns) is not int or q.timestamp_ns<=previous or not 0<q.bid_ticks<q.ask_ticks:
            raise ValueError("Invalid quote stream")
        previous=q.timestamp_ns
        if not entry[0]<=q.timestamp_ns<=exit[0]:
            continue
        observed.add(q.timestamp_ns)
        price=q.bid_ticks if side=="buy" else q.ask_ticks
        result=round_trip(side=side,entry_ticks=entry[1],exit_ticks=price,quantity=quantity,tick_value=tick_value,fee_per_side=fee_per_side,entry_slippage_ticks=slippage_ticks,exit_slippage_ticks=slippage_ticks)
        worst=max(worst,-result.net)
    if not {entry[0],exit[0]}<=observed:
        raise ValueError("Missing boundary quotes")
    return worst
