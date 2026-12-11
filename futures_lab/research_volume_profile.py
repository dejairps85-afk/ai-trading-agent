"""Single-contract, single-session trade profile; caller supplies validated trades."""
from fractions import Fraction
from collections import defaultdict

def volume_profile(trades, *, value_fraction=Fraction(7,10)):
    if not isinstance(value_fraction,Fraction) or not 0<value_fraction<=1:
        raise ValueError("Invalid value area fraction")
    levels=defaultdict(lambda:[0,0,0])
    total=weighted=0
    for price_ticks,quantity,side in trades:
        if type(price_ticks) is not int or price_ticks<=0 or type(quantity) is not int or quantity<=0:
            raise ValueError("Invalid trade")
        if side not in ("BUY","SELL","UNKNOWN","RLP"):
            raise ValueError("Invalid aggression")
        index={"BUY":0,"SELL":1,"UNKNOWN":2,"RLP":2}[side]
        levels[price_ticks][index]+=quantity
        total+=quantity
        weighted+=price_ticks*quantity
    if not total:
        raise ValueError("Empty profile")
    prices=sorted(levels)
    volumes=[sum(levels[p]) for p in prices]
    poc=max(range(len(prices)),key=lambda i:(volumes[i],-prices[i]))
    lo=hi=poc
    covered=volumes[poc]
    while covered<total*value_fraction:
        left=volumes[lo-1] if lo else -1
        right=volumes[hi+1] if hi+1<len(prices) else -1
        if left>=right:
            lo-=1
            covered+=left
        else:
            hi+=1
            covered+=right
    rows=tuple(dict(price_ticks=p,buy=levels[p][0],sell=levels[p][1],
        unknown=levels[p][2],volume=sum(levels[p]),delta=levels[p][0]-levels[p][1]) for p in prices)
    return dict(levels=rows,total_volume=total,vwap_ticks=Fraction(weighted,total),
        poc_ticks=prices[poc],val_ticks=prices[lo],vah_ticks=prices[hi],
        value_coverage=Fraction(covered,total),delta=sum(r["delta"] for r in rows),
        aggression_coverage=Fraction(sum(r["buy"]+r["sell"] for r in rows),total),
        mode="PAPER_ONLY",training_approved=False,live_approved=False)
