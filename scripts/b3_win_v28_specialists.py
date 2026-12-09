"""Offline directional specialists; binary targets and explicit abstention."""
from fractions import Fraction
from random import Random
from futures_lab.research_forest import grow
from scripts.b3_win_mbo_temporal_forest import FlowForest,vector51
from scripts.b3_win_v3_net_entry import outcome
from scripts.b3_win_deep_barrier_training import DELAYS

def fit_specialist(samples,side):
    if side not in (-1,1): raise ValueError("Invalid side")
    groups={0:[],1:[]}
    for s in samples:
        y=int(all(outcome(s,side,d,fee=2)[1]>0 for d in DELAYS))
        groups[y].append((vector51(s.inputs),y))
    if min(map(len,groups.values()))<3: raise ValueError("Insufficient binary classes")
    rng=Random(42)
    n=min(1666,max(map(len,groups.values())))
    rows=[x for y in (0,1) for x in rng.choices(groups[y],k=n)]
    rng.shuffle(rows)
    return FlowForest(tuple(grow(rng.choices(rows,k=len(rows)),4,rng,3) for _ in range(25)))

def confidence(model,x):
    votes=model.votes(x)
    return Fraction(sum(v==1 for v in votes),len(votes))

def decision(x,regime,buy,sell,buy_threshold,sell_threshold):
    if regime==1 and buy_threshold is not None and confidence(buy,x)>=buy_threshold: return 1
    if regime==-1 and sell_threshold is not None and confidence(sell,x)>=sell_threshold: return -1
    return 0

def self_test():
    class Stub:
        def votes(self,x): return (1,1,1,0)
    m=Stub(); t=Fraction(3,4)
    assert decision((),1,m,m,t,t)==1
    assert decision((),-1,m,m,t,t)==-1
    assert decision((),0,m,m,t,t)==0
    assert decision((),1,m,m,None,t)==0
    assert decision((),1,m,m,Fraction(4,5),t)==0
if __name__=="__main__": self_test()
