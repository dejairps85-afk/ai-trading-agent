"""Descriptive experiments on unverified capture candidates, never production evidence."""
from fractions import Fraction

def describe_candidates(trades):
    rows=tuple(trades)
    if not 0<len(rows)<=100000:
        raise ValueError("Invalid sample size")
    identities={(t.symbol,t.security_id) for t in rows}
    if len(identities)!=1:
        raise ValueError("Mixed instruments")
    if len({t.trade_id for t in rows})!=len(rows):
        raise ValueError("Duplicate trade identity")
    if any(type(t.quantity) is not int or t.quantity<=0 or type(t.ticks) is not int or t.ticks<=0 for t in rows):
        raise ValueError("Invalid candidate")
    quantities=sorted(t.quantity for t in rows)
    n=len(rows)
    total=sum(quantities)
    median=Fraction(quantities[(n-1)//2]+quantities[n//2],2)
    return dict(mode="PAPER_ONLY",purpose="EXPLORATORY_ONLY",
                provenance_verified=False,training_approved=False,
                performance_evidence=False,observations=n,volume=total,
                mean_quantity=str(Fraction(total,n)),median_quantity=str(median),
                max_quantity=quantities[-1],
                single_contract_trades=quantities.count(1),
                vwap_ticks=str(Fraction(sum(t.ticks*t.quantity for t in rows),total)))
