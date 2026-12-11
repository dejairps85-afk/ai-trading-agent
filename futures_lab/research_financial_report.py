"""Financial reporting for simulated closed trades, not live performance."""
from collections import Counter
from decimal import Decimal
from .research_performance import measure_performance

def financial_report(replay,*,initial_equity):
    if not isinstance(initial_equity,Decimal) or not initial_equity.is_finite() or initial_equity<=0:
        raise ValueError("Invalid initial equity")
    if replay["mode"]!="PAPER_ONLY":
        raise ValueError("Paper replay required")
    reports=replay["reports"]
    counts=Counter(r["status"] for r in reports)
    if set(counts)-{"closed","unclosed","no_entry","busy","neutral","abstained"}:
        raise ValueError("Unknown replay status")
    results=tuple(r["result"] for r in reports if r["status"]=="closed")
    performance=measure_performance(results,initial_equity=initial_equity) if results else None
    net=sum((r.net for r in results),Decimal(0))
    gross=sum((r.gross for r in results),Decimal(0))
    fees=sum((r.fees for r in results),Decimal(0))
    slippage=sum((r.slippage for r in results),Decimal(0))
    if net!=gross-fees-slippage or initial_equity+net!=replay["realized_equity"]:
        raise ValueError("Accounting mismatch")
    if (performance.max_drawdown if performance else Decimal(0))!=replay["realized_drawdown"]:
        raise ValueError("Drawdown mismatch")
    return dict(performance=performance,status_counts=dict(counts),gross=gross,fees=fees,slippage=slippage,net=net,
                realized_return=net/initial_equity,unresolved_position=bool(counts["unclosed"]),
                halt=replay["halt"],mode="PAPER_ONLY",training_approved=False)
