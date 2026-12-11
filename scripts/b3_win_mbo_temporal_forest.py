"""Offline MBO challenger: fit new prefix, calibrate next prefix, evaluate later prefix; reserve last quarter."""
import json
from pathlib import Path
from fractions import Fraction
from scripts.b3_win_v3_net_entry import prepare,label,restore,outcome,prior,digest
from scripts.b3_win_extended_v2_transfer import load,fit_record
from scripts.b3_win_deep_barrier_training import DELAYS,THRESHOLDS,gate
from scripts.b3_win_adaptive_exit import report

from scripts.b3_win_absorption_dynamics import windows,self_test
from scripts.b3_win_adaptive_exit import Market
from scripts.b3_win_exit_sweep import partition

def prepare(items):
    m=Market(items); w=windows(items)
    return partition(m,w,0,len(w),len(m.seq))

from collections import Counter
from random import Random
from futures_lab.research_forest import grow,majority
from scripts.b3_win_frozen_transfer import encode

def vector51(x):
    if len(x)!=51 or any(type(v) not in (int,Fraction) for v in x):
        raise ValueError("Invalid 51-feature vector")
    return tuple(map(Fraction,x))

class FlowForest:
    def __init__(self,trees): self.trees=trees
    def votes(self,inputs):
        x=vector51(inputs)
        def vote(node):
            while isinstance(node,tuple):
                j,cut,l,r=node
                node=l if x[j]<=cut else r
            return node
        return tuple(vote(t) for t in self.trees)
    def predict(self,x): return majority(self.votes(x))

def decode51(node):
    if type(node) is int and node in (-1,0,1): return node
    j,c,l,r=node
    if type(j) is not int or not 0<=j<51: raise ValueError("Invalid tree index")
    return (j,Fraction(c),decode51(l),decode51(r))

def fit51(train):
    groups={c:[(vector51(s.inputs),c) for s in train if s.target==c] for c in (-1,0,1)}
    if min(map(len,groups.values()))<3: raise ValueError("Insufficient classes")
    rng=Random(42); n=min(1666,max(map(len,groups.values())))
    rows=[s for c in (-1,0,1) for s in rng.choices(groups[c],k=n)]
    rng.shuffle(rows); rng=Random(42)
    model=FlowForest(tuple(grow(rng.choices(rows,k=len(rows)),4,rng,3) for _ in range(25)))
    record=dict(trees=[encode(t) for t in model.trees],train=len(train),classes=dict(Counter(s.target for s in train)))
    restored=FlowForest(tuple(decode51(t) for t in record["trees"]))
    if any(model.votes(s.inputs)!=restored.votes(s.inputs) for s in train): raise ValueError("Roundtrip mismatch")
    return record,restored

