"""Offline comparison of paired shadow predictions, not deployment approval."""
import json
from decimal import Decimal
from fractions import Fraction
from .research_learning_gate import Evaluation, screen_challenger


def compare_shadow(store, *, symbol, regime, champion_id, challenger_id,
                   selection_end_ns, start_ns, cutoff_ns, maturity_ns,
                   min_coverage, **policy):
    if any(type(v) is not int for v in (selection_end_ns,start_ns,cutoff_ns,maturity_ns)):
        raise ValueError("Invalid time types")
    if not 0 <= selection_end_ns < start_ns < cutoff_ns or maturity_ns <= 0:
        raise ValueError("Invalid time bounds")
    if not isinstance(min_coverage,Fraction) or not 0 < min_coverage <= 1:
        raise ValueError("Invalid coverage")
    if not champion_id or not challenger_id or champion_id == challenger_id:
        raise ValueError("Distinct models required")
    def collect(model):
        rows = {}
        for stamp,payload,observed,net in store.db.execute("""
            SELECT d.decision_ns,d.features,o.observed_ns,o.net
            FROM decisions d LEFT JOIN outcomes o ON d.id=o.id
            WHERE d.symbol=? AND d.model=? AND d.decision_ns>=?
            AND d.decision_ns<? AND d.direction IN (-1,1)
            ORDER BY d.decision_ns
            """,(symbol,model,start_ns,cutoff_ns-maturity_ns)):
            f=json.loads(payload)
            if f.get("kind")!="adaptive_shadow_v1" or f.get("regime")!=regime or f.get("selection_end_ns")!=selection_end_ns:
                continue
            if stamp in rows:
                raise ValueError("Duplicate decision timestamp")
            rows[stamp]=Decimal(net) if observed is not None and observed<cutoff_ns else None
        return rows
    a,b=collect(champion_id),collect(challenger_id)
    def coverage(rows):
        return Fraction(sum(v is not None for v in rows.values()),len(rows)) if rows else Fraction(0)
    ca,cb=coverage(a),coverage(b)
    reasons=[]
    if min(ca,cb)<min_coverage:
        reasons.append("insufficient_coverage")
    if a.keys()!=b.keys():
        reasons.append("unpaired_decisions")
    paired=[t for t in sorted(a.keys() & b.keys()) if a[t] is not None and b[t] is not None]
    if len(paired)!=len(a) or len(paired)!=len(b):
        reasons.append("incomplete_paired_outcomes")
    base=dict(champion_coverage=ca,challenger_coverage=cb,paired_count=len(paired),
              mode="PAPER_ONLY",training_approved=False,deployment_approved=False,live_approved=False)
    if reasons:
        return dict(base,screen_passed=False,reasons=tuple(reasons))
    def evaluate(model,rows):
        equity=peak=drawdown=Decimal(0)
        for t in paired:
            equity+=rows[t]
            peak=max(peak,equity)
            drawdown=max(drawdown,peak-equity)
        return Evaluation(model,"shadow:"+symbol+":"+regime,start_ns,cutoff_ns,
                          selection_end_ns,len(paired),equity,drawdown)
    result=screen_challenger(evaluate(champion_id,a),evaluate(challenger_id,b),**policy)
    return dict(base,**{k:v for k,v in result.items() if k not in base})
