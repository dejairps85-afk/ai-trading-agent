"""Paper-only single-signal execution; never submits orders."""
from decimal import Decimal
from .research_latency import select_fill, QuoteIndex
from .research_execution import round_trip
from .research_baseline import validate_target

def simulate_signal(sample,direction,quotes,*,holding_ns,latency_ns,timeout_ns,quantity,tick_value,fee_per_side,slippage_ticks,max_position_loss=None):
    if max_position_loss is not None and (not isinstance(max_position_loss,Decimal) or not max_position_loss.is_finite() or max_position_loss<=0):
        raise ValueError("Invalid stop limit")
    if direction is not None:
        validate_target(direction)
    if any(type(v) is not int for v in (holding_ns,latency_ns,timeout_ns,quantity,slippage_ticks)) or min(holding_ns,latency_ns,quantity)<=0 or min(timeout_ns,slippage_ticks)<0:
        raise ValueError("Invalid execution settings")
    if not 0<=sample.start_ns<sample.end_ns:
        raise ValueError("Invalid decision horizon")
    if direction in (None,0):
        return dict(status="abstained" if direction is None else "neutral",mode="PAPER_ONLY")
    quotes=quotes if isinstance(quotes,QuoteIndex) else QuoteIndex(quotes)
    side="buy" if direction==1 else "sell"
    options=dict(symbol=sample.symbol,latency_ns=latency_ns,timeout_ns=timeout_ns,quantity=quantity)
    entry=select_fill(quotes,side=side,decision_ns=sample.end_ns,**options)
    if entry is None:
        return dict(status="no_entry",mode="PAPER_ONLY")
    deadline=entry[0]+holding_ns
    reason="time"
    if max_position_loss is not None:
        previous=-1
        for q in quotes.from_time(entry[0]):
            if q.symbol!=sample.symbol or type(q.timestamp_ns) is not int or q.timestamp_ns<=previous or not 0<q.bid_ticks<q.ask_ticks:
                raise ValueError("Invalid stop quote stream")
            previous=q.timestamp_ns
            if q.timestamp_ns<entry[0]:
                continue
            if q.timestamp_ns>=deadline:
                break
            mark=round_trip(side=side,entry_ticks=entry[1],exit_ticks=q.bid_ticks if side=="buy" else q.ask_ticks,quantity=quantity,tick_value=tick_value,fee_per_side=fee_per_side,entry_slippage_ticks=slippage_ticks,exit_slippage_ticks=slippage_ticks)
            if mark.net<=-max_position_loss:
                deadline=q.timestamp_ns
                reason="stop"
                break
    exit=select_fill(quotes,side="sell" if side=="buy" else "buy",decision_ns=deadline,**options)
    if exit is None:
        return dict(status="unclosed",entry=entry,exit_reason=reason,mode="PAPER_ONLY")
    result=round_trip(side=side,entry_ticks=entry[1],exit_ticks=exit[1],quantity=quantity,tick_value=tick_value,fee_per_side=fee_per_side,entry_slippage_ticks=slippage_ticks,exit_slippage_ticks=slippage_ticks)
    return dict(status="closed",entry=entry,exit_reason=reason,exit=exit,result=result,mode="PAPER_ONLY")
