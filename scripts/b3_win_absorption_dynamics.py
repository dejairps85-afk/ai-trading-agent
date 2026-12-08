"""Causal packet-window absorption proxies, not verified iceberg or aggressor labels."""
from fractions import Fraction as F
from collections import defaultdict
from types import SimpleNamespace
from scripts.b3_win_flow_dynamics import windows as base
from scripts.b3_win_adaptive_exit import LOOKBACK

def extra(blocks):
    if len(blocks)!=LOOKBACK or any(not b for b in blocks): raise ValueError("Incomplete window")
    rows=[r for b in blocks for r in b]
    first,last=rows[0],rows[-1]
    def volume(rs,side): return sum(r["quantity"] for r in rs if r["inferred_side"]==side)
    def replen(side):
        keys=("added","increased")
        d=[last["prior_flow"][side][k]-first["prior_flow"][side][k] for k in keys]
        if min(d)<0: raise ValueError("Counter regression")
        return sum(d)
    buy,sell=volume(rows,"buy"),volume(rows,"sell")
    total=sum(r["quantity"] for r in rows)
    if total<=0: raise ValueError("Invalid volume")
    up=max(0,max(r["price_ticks"] for r in rows)-first["price_ticks"])
    down=max(0,first["price_ticks"]-min(r["price_ticks"] for r in rows))
    a,b=replen("sell"),replen("buy")
    early=[r for g in blocks[:LOOKBACK//2] for r in g]
    late=[r for g in blocks[LOOKBACK//2:] for r in g]
    def pressure(rs): return F(volume(rs,"buy")-volume(rs,"sell"),max(1,sum(r["quantity"] for r in rs)))
    def rate(rs): return F(sum(r["quantity"] for r in rs),max(1,rs[-1]["sequence"]-rs[0]["sequence"]))
    return (F(buy,total*(1+up)),F(sell,total*(1+down)),
            F(a,max(1,buy)),F(b,max(1,sell)),
            F(max(r["quantity"] for r in rows)*len(rows),total),
            pressure(late)-pressure(early),rate(late)-rate(early))

def windows(items):
    grouped=defaultdict(list)
    for r in items: grouped[r["sequence"]].append(r)
    seq=list(grouped)
    return [SimpleNamespace(**{**vars(s),"inputs":s.inputs+extra([grouped[x] for x in seq[i*LOOKBACK:(i+1)*LOOKBACK]])}) for i,s in enumerate(base(items))]

def self_test():
    def row(i,side,p):
        return dict(sequence=i,quantity=10,inferred_side=side,price_ticks=p,prior_flow={s:{"added":i if s=="sell" else 0,"increased":0} for s in ("buy","sell")})
    flat=[[row(i,"buy",100)] for i in range(LOOKBACK)]
    moving=[[row(i,"buy",100+i)] for i in range(LOOKBACK)]
    assert extra(flat)[0]==1 and extra(moving)[0]<1
    assert extra(flat)[2]>0 and extra(flat)[1]==0
    assert len(extra(flat))==7
if __name__=="__main__": self_test()
