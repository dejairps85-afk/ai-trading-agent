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

def vector26(x):
    if len(x)!=26 or any(type(v) not in (int,Fraction) for v in x):
        raise ValueError("Invalid 26-feature vector")
    return tuple(map(Fraction,x))

class FlowForest:
    def __init__(self,trees): self.trees=trees
    def votes(self,inputs):
        x=vector26(inputs)
        def vote(node):
            while isinstance(node,tuple):
                j,cut,l,r=node
                node=l if x[j]<=cut else r
            return node
        return tuple(vote(t) for t in self.trees)
    def predict(self,x): return majority(self.votes(x))

def decode26(node):
    if type(node) is int and node in (-1,0,1): return node
    j,c,l,r=node
    if type(j) is not int or not 0<=j<26: raise ValueError("Invalid tree index")
    return (j,Fraction(c),decode26(l),decode26(r))

def fit26(train):
    groups={c:[(vector26(s.inputs),c) for s in train if s.target==c] for c in (-1,0,1)}
    if min(map(len,groups.values()))<3: raise ValueError("Insufficient classes")
    rng=Random(42); n=min(1666,max(map(len,groups.values())))
    rows=[s for c in (-1,0,1) for s in rng.choices(groups[c],k=n)]
    rng.shuffle(rows); rng=Random(42)
    model=FlowForest(tuple(grow(rng.choices(rows,k=len(rows)),4,rng,3) for _ in range(25)))
    record=dict(trees=[encode(t) for t in model.trees],train=len(train),classes=dict(Counter(s.target for s in train)))
    restored=FlowForest(tuple(decode26(t) for t in record["trees"]))
    if any(model.votes(s.inputs)!=restored.votes(s.inputs) for s in train): raise ValueError("Roundtrip mismatch")
    return record,restored

def main():
    self_test()
    old=prior()
    items,h,m,_=load(Path("b3-data"))
    if h!=old["hashes"] or m.get("reference_run")!=47415684573 or m.get("warmup_packets")!=2750000 or m.get("overlap_sequence_count")!=0:
        raise ValueError("Replay identity mismatch")
    if min(r["sequence"] for r in items)<=2768851: raise ValueError("Overlap")
    seq=sorted({r["sequence"] for r in items})
    a,b,c=[seq[len(seq)*n//100] for n in (40,55,75)]
    train=label(prepare([r for r in items if r["sequence"]<a]))
    cal=prepare([r for r in items if a<=r["sequence"]<b])
    val=prepare([r for r in items if b<=r["sequence"]<c])
    if min(len(train),len(cal),len(val))<20: raise ValueError("Insufficient windows")
    historical=[]
    last=-1
    for folder in ("first-replay","reference-replay","deep-replay"):
        rows,hashes,_,_=load(Path(folder),old["cutoff"] if folder=="deep-replay" else None)
        if hashes!=h or min(r["sequence"] for r in rows)<=last: raise ValueError("Historical provenance mismatch")
        last=max(r["sequence"] for r in rows)
        historical.extend(label(prepare(rows)))
    if len(historical)!=old["models"]["expanded"]["train"] or last>=min(r["sequence"] for r in items): raise ValueError("Historical eligibility mismatch")
    train=historical+train
    record,model=fit26(train)
    candidates=[]
    for t in THRESHOLDS:
        q=report(cal,[gate(model.votes(s.inputs),t) for s in cal],lambda s,d,k:outcome(s,d,k,fee=2))
        worst=min(z["net_ticks"] for z in q.values())
        if worst>0 and all(z["signals"]>=5 for z in q.values()): candidates.append((worst,t))
    selected=max(candidates)[1] if candidates else None
    frozen=dict(model=record,selected=str(selected) if selected is not None else "flat",cutoffs=[a,b,c],feature_count=26,source_hashes=h,live_approved=False,training_approved=False)
    p=Path("win-mbo-challenger.json");p.write_text(json.dumps(frozen,sort_keys=True))
    preds={"flat":[0]*len(val),"always_buy":[1]*len(val),"always_sell":[-1]*len(val),"challenger":[model.predict(s.inputs) for s in val],"challenger_filtered":[gate(model.votes(s.inputs),selected) if selected is not None else 0 for s in val]}
    for name,r in old["models"].items(): preds[name]=[restore(r).predict(s.inputs[:8]) for s in val]
    result=dict(model_sha256=digest(p),train=len(train),calibration=len(cal),validation=len(val),classes=record["classes"],selected=frozen["selected"],reused_validation=True,same_capture=True,independent_session=False,reserve_sequences=sum(x>=c for x in seq),results={})
    for g,stop in ((16,8),(20,15),(30,15)):
        result["results"][f"{5*g}/{5*stop}"]={f"{name}/fee{fee}":report(val,pred,lambda s,d,k:outcome(s,d,k,g,stop,fee)) for name,pred in preds.items() for fee in (1,2)}
    Path("win-mbo-challenger-report.json").write_text(json.dumps(result,indent=2))
    print("MBO_CHALLENGER "+json.dumps(result))
if __name__=="__main__": main()
