"""Quote-inferred absorption proxies, not verified execution attribution."""
from fractions import Fraction

def absorption_features(rows):
    if not rows:
        raise ValueError("Empty window")
    total=sum(r["quantity"] for r in rows)
    if total<=0:
        raise ValueError("Invalid volume")
    first,last=rows[0],rows[-1]
    displacement=last["price_ticks"]-first["price_ticks"]
    buy=sum(r["quantity"] for r in rows if r["inferred_side"]=="buy")
    sell=sum(r["quantity"] for r in rows if r["inferred_side"]=="sell")
    def replenish(side):
        a,b=first["prior_flow"][side],last["prior_flow"][side]
        changes=[b[k]-a[k] for k in ("added","increased","repriced_in")]
        if any(type(v) is not int or v<0 for v in changes):
            raise ValueError("Invalid cumulative flow")
        return Fraction(sum(changes),total)
    return (Fraction(buy,total*(1+max(0,displacement))),
            Fraction(sell,total*(1+max(0,-displacement))),
            replenish("sell"),replenish("buy"))
