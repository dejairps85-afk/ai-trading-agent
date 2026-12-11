"""Hard expert routing from past paper evaluations; no live execution."""
from dataclasses import dataclass
from decimal import Decimal
from fractions import Fraction

@dataclass(frozen=True)
class ExpertEvidence:
    expert: str
    symbol: str
    state: tuple
    evaluated_until_ns: int
    trades: int
    net: Decimal
    drawdown: Decimal

def route_expert(evidence, experts, *, symbol, state, as_of_ns, min_trades, max_drawdown):
    if type(as_of_ns) is not int or as_of_ns<0 or type(min_trades) is not int or min_trades<1:
        raise ValueError("Invalid routing policy")
    if not isinstance(max_drawdown,Decimal) or not max_drawdown.is_finite() or max_drawdown<0:
        raise ValueError("Invalid risk limit")
    result=dict(expert=None,direction=None,mode="PAPER_ONLY",live_approved=False)
    if state is None:
        return dict(result,reason="missing_state")
    eligible=[]
    seen=set()
    for e in evidence:
        if e.symbol!=symbol or e.state!=state:
            continue
        if type(e.evaluated_until_ns) is not int or not 0<=e.evaluated_until_ns<as_of_ns:
            continue
        if e.expert in seen:
            raise ValueError("Ambiguous expert evidence")
        seen.add(e.expert)
        if type(e.trades) is not int or e.trades<0:
            raise ValueError("Invalid trade count")
        if any(not isinstance(v,Decimal) or not v.is_finite() for v in (e.net,e.drawdown)) or e.drawdown<0:
            raise ValueError("Invalid financial evidence")
        if e.expert in experts and e.trades>=min_trades and e.net>0 and e.drawdown<=max_drawdown:
            eligible.append(e)
    if not eligible:
        return dict(result,reason="no_qualified_expert")
    winner=min(eligible,key=lambda e:(-Fraction(e.net)/e.trades,e.drawdown,e.expert))
    direction=experts[winner.expert].decide(state)
    if direction is not None and (type(direction) is not int or direction not in (-1,0,1)):
        raise ValueError("Invalid expert decision")
    return dict(result,expert=winner.expert,direction=direction,reason="selected")
