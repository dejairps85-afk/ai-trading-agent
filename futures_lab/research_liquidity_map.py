"""Offline price-level liquidity mapping; sampled persistence is not fill attribution."""
from collections import defaultdict, deque
from fractions import Fraction

class LiquidityMap:
    def __init__(self, window=20):
        if type(window) is not int or not 2<=window<=1000:
            raise ValueError("Invalid window")
        self.history=deque(maxlen=window)
        self.last_sequence=None

    def observe(self, sequence, bids, asks, trades=()):
        if type(sequence) is not int or (self.last_sequence is not None and sequence<=self.last_sequence):
            raise ValueError("Nonmonotonic observation")
        sides=[]
        for levels in (bids,asks):
            d={}
            for p,q in levels:
                if type(p) is not int or type(q) is not int or q<=0 or p in d:
                    raise ValueError("Invalid price level")
                d[p]=q
            sides.append(d)
        if not all(sides) or max(sides[0])>=min(sides[1]):
            raise ValueError("Invalid two-sided book")
        volume=defaultdict(int)
        for p,q in trades:
            if type(p) is not int or type(q) is not int or q<=0:
                raise ValueError("Invalid trade")
            volume[p]+=q
        self.history.append((sides,dict(volume)))
        self.last_sequence=sequence

    def levels(self, min_quantity, min_presence=Fraction(3,4)):
        if not self.history or min_quantity<=0 or not 0<min_presence<=1:
            raise ValueError("Invalid mapping request")
        n=len(self.history)
        latest=self.history[-1][0]
        result=[]
        for side in (0,1):
            best=max(latest[0]) if side==0 else min(latest[1])
            for p,q in latest[side].items():
                if q<min_quantity: continue
                series=[s[side].get(p,0) for s,_ in self.history]
                presence=Fraction(sum(v>=min_quantity for v in series),n)
                if presence<min_presence: continue
                result.append(dict(side="support" if side==0 else "resistance",
                    price_ticks=p,quantity=q,presence=presence,distance_ticks=abs(p-best),
                    added_proxy=sum(max(0,b-a) for a,b in zip(series,series[1:])),
                    removed_proxy=sum(max(0,a-b) for a,b in zip(series,series[1:])),
                    executed_volume=sum(v.get(p,0) for _,v in self.history)))
        return sorted(result,key=lambda r:(r["side"],r["distance_ticks"]))
