"""Offline challenger screening; never deploys or trains a model."""
from dataclasses import dataclass
from decimal import Decimal

@dataclass(frozen=True)
class Evaluation:
    model_id: str
    dataset_id: str
    test_start_ns: int
    test_end_ns: int
    train_end_ns: int
    trades: int
    net: Decimal
    drawdown: Decimal

def screen_challenger(champion, challenger, *, min_trades, min_improvement, max_drawdown):
    if type(min_trades) is not int or min_trades<=0:
        raise ValueError("Invalid trade threshold")
    for x in (min_improvement,max_drawdown):
        if not isinstance(x,Decimal) or not x.is_finite() or x<=0:
            raise ValueError("Invalid policy")
    for e in (champion,challenger):
        if not e.model_id or not e.dataset_id:
            raise ValueError("Missing identity")
        if any(type(v) is not int for v in (e.train_end_ns,e.test_start_ns,e.test_end_ns,e.trades)):
            raise ValueError("Invalid evaluation")
        if not 0<=e.train_end_ns<e.test_start_ns<e.test_end_ns or e.trades<0:
            raise ValueError("Invalid chronology")
        if any(not isinstance(v,Decimal) or not v.is_finite() for v in (e.net,e.drawdown)) or e.drawdown<0:
            raise ValueError("Invalid financial metrics")
    if champion.model_id==challenger.model_id or (champion.dataset_id,champion.test_start_ns,champion.test_end_ns)!=(challenger.dataset_id,challenger.test_start_ns,challenger.test_end_ns):
        raise ValueError("Require distinct models and identical evaluation window")
    reasons=[]
    if min(champion.trades,challenger.trades)<min_trades: reasons.append("insufficient_trades")
    if challenger.net<=0: reasons.append("nonpositive_net")
    if challenger.net-champion.net<min_improvement: reasons.append("insufficient_improvement")
    if challenger.drawdown>min(max_drawdown,champion.drawdown): reasons.append("excess_drawdown")
    return dict(screen_passed=not reasons,reasons=tuple(reasons),
        candidate_id=challenger.model_id,mode="PAPER_ONLY",
        deployment_approved=False,training_approved=False,live_approved=False)
