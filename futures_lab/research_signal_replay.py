"""Sequential paper replay; realized risk only, no broker orders."""
from decimal import Decimal
from .research_latency import QuoteIndex
from .research_signal_execution import simulate_signal

def replay_signals(signals,quotes,*,initial_equity,max_drawdown,max_quantity,**execution):
    if any(not isinstance(v,Decimal) or not v.is_finite() or v<=0 for v in (initial_equity,max_drawdown)):
        raise ValueError("Invalid capital limits")
    if type(max_quantity) is not int or max_quantity<=0 or type(execution.get("quantity")) is not int or not 0<execution["quantity"]<=max_quantity:
        raise ValueError("Invalid position size")
    signals=tuple(signals)
    quotes=quotes if isinstance(quotes,QuoteIndex) else QuoteIndex(quotes)
    if len({s.symbol for s,_ in signals}|{q.symbol for q in quotes})>1:
        raise ValueError("Mixed contracts")
    previous=-1
    for s,_ in signals:
        if not 0<=s.start_ns<s.end_ns or s.end_ns<=previous:
            raise ValueError("Unordered decisions")
        previous=s.end_ns
    equity=peak=initial_equity
    drawdown=Decimal(0)
    busy_until=-1
    reports=[]
    halt=None
    for sample,direction in signals:
        if halt:
            break
        if sample.end_ns<=busy_until:
            reports.append(dict(status="busy"))
            continue
        result=simulate_signal(sample,direction,quotes,**execution)
        reports.append(result)
        if result["status"]=="unclosed":
            halt="unresolved_position"
        elif result["status"]=="closed":
            busy_until=result["exit"][0]
            equity+=result["result"].net
            peak=max(peak,equity)
            drawdown=max(drawdown,peak-equity)
            if equity<=0 or drawdown>=max_drawdown:
                halt="capital_limit"
        elif result["status"]=="no_entry":
            busy_until=sample.end_ns+execution["latency_ns"]+execution["timeout_ns"]
    return dict(reports=tuple(reports),realized_equity=equity,realized_drawdown=drawdown,halt=halt,mode="PAPER_ONLY",training_approved=False)
