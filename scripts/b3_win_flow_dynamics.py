"""Causal depth and flow-dynamics feature ablation."""
from fractions import Fraction as F
from collections import defaultdict
from types import SimpleNamespace
from scripts.b3_win_entry_features import windows as base_windows, trade_pressure
from scripts.b3_win_adaptive_exit import LOOKBACK

def extra(blocks):
    rows=[r for b in blocks for r in b]
    first,last=rows[0],rows[-1]
    def imbalance(r):
        b,a=r["bid_quantity"],r["ask_quantity"]
        return F(b-a,max(1,b+a))
    im=[imbalance(b[-1]) for b in blocks]
    n=len(im)//2
    depth=max(1,first["bid_quantity"]+first["ask_quantity"])
    def flow(side,keys):
        return sum(last["prior_flow"][side][k]-first["prior_flow"][side][k] for k in keys)
    adds=("added","increased","repriced_in")
    removes=("removed","decreased","repriced_out")
    ba,sa=flow("buy",adds),flow("sell",adds)
    br,sr=flow("buy",removes),flow("sell",removes)
    if min(ba,sa,br,sr)<0: raise ValueError("Flow counter regression")
    span=max(1,last["sequence"]-first["sequence"])
    return (im[-1],sum(im)/len(im),sum(im[n:])/len(im[n:])-sum(im[:n])/n,
            F(sum((x>0)-(x<0) for x in im),len(im)),
            F(ba-sa,depth),F(sr-br,depth),F(ba+sa,span),F(br+sr,span),
            F(ba+sr-br-sa,max(1,ba+sa+br+sr)),
            F(last["price_ticks"]-first["price_ticks"],max(1,sum(r["quantity"] for r in rows))),
            F(sum(r["quantity"] for r in rows),span))

def windows(items):
    grouped=defaultdict(list)
    for r in items: grouped[r["sequence"]].append(r)
    seq=list(grouped)
    out=[]
    for i,s in enumerate(base_windows(items)):
        blocks=[grouped[x] for x in seq[i*LOOKBACK:(i+1)*LOOKBACK]]
        out.append(SimpleNamespace(**{**vars(s),"inputs":s.inputs+extra(blocks)}))
    return out
