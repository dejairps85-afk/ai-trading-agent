"""Offline WIN barrier research. Sparse quotes are not verified fills."""
import json
from bisect import bisect_left
from collections import Counter
from fractions import Fraction
from pathlib import Path
from random import Random
from types import SimpleNamespace
from futures_lab.research_forest import fit_forest, majority
from scripts.b3_book_training import samples

FEE=2
CONFIGS=((10,5),(20,10))
DELAYS=(1,5,20)
THRESHOLDS=tuple(map(Fraction,("0.60","0.70","0.80","0.90")))

class QuotePath:
    def __init__(self,quotes):
        self.quotes=tuple(quotes)
        self.seq=tuple(q[0] for q in quotes)
        if any(y<=x for x,y in zip(self.seq,self.seq[1:])) or any(not 0<b<a for _,b,a in quotes):
            raise ValueError("Invalid quote path")
    def outcome(self,s,direction,gain,stop,delay,boundary):
        if direction not in (-1,1) or gain<10 or gain!=2*stop or delay<1:
            raise ValueError("Invalid barrier configuration")
        i=bisect_left(self.seq,s.end_ns-1+delay)
        j=bisect_left(self.seq,s.label_end_ns-1+delay)
        if j>=len(self.seq) or i>=j or self.seq[i]>=s.label_end_ns-1 or self.seq[j]>=boundary:
            return None
        _,bid,ask=self.quotes[i]
        entry=ask if direction==1 else bid
        for k in range(i,j+1):
            _,b,a=self.quotes[k]
            gross=b-entry if direction==1 else entry-a
            if gross>=gain:
                return ("gain",gain-FEE)
            if gross<=-stop:
                return ("stop",gross-FEE)
        return ("timeout",gross-FEE)

def self_test():
    s=SimpleNamespace(end_ns=2,label_end_ns=5)
    assert QuotePath([(2,100,101),(3,111,112),(4,90,91),(5,100,101)]).outcome(s,1,10,5,1,6)==("gain",8)
    assert QuotePath([(2,100,101),(3,94,95),(4,111,112),(5,100,101)]).outcome(s,1,10,5,1,6)==("stop",-9)
    assert QuotePath([(2,100,101),(3,89,90),(4,111,112),(5,100,101)]).outcome(s,-1,10,5,1,6)==("gain",8)
    assert QuotePath([(2,100,101),(3,103,104),(5,104,105)]).outcome(s,1,10,5,1,6)==("timeout",1)
    assert QuotePath([(2,100,101),(5,111,112)]).outcome(s,1,10,5,1,5) is None

def fit_balanced(rows):
    groups={c:[s for s in rows if s.target==c] for c in (-1,0,1)}
    if min(map(len,groups.values()))<3: return None
    rng=Random(42)
    n=min(1666,max(map(len,groups.values())))
    train=[s for c in (-1,0,1) for s in rng.choices(groups[c],k=n)]
    rng.shuffle(train)
    return fit_forest(train,trees=25,max_depth=4)

def gate(votes,threshold):
    d=majority(votes)
    return d if d and Fraction(votes.count(d),len(votes))>=threshold else 0

def experiment(rows,path,gain,stop):
    cutoff=int(len(rows)*.8)
    folds=[]
    def partition(lo,hi,boundary):
        out=[]
        for s in rows[lo:hi]:
            outcomes={(d,delay):path.outcome(s,d,gain,stop,delay,boundary) for d in (-1,1) for delay in DELAYS}
            if any(v is None for v in outcomes.values()): continue
            winners=[d for d in (-1,1) if outcomes[d,1][0]=="gain"]
            target=winners[0] if len(winners)==1 else 0
            out.append(SimpleNamespace(**{**vars(s),"target":target,"outcomes":outcomes}))
        return out
    def report(val,pred):
        result={}
        for delay in DELAYS:
            outcomes=[s.outcomes[d,delay] for s,d in zip(val,pred) if d]
            counts=Counter(t for t,_ in outcomes)
            result[str(delay)]=dict(signals=len(outcomes),gain=counts["gain"],stop=counts["stop"],timeout=counts["timeout"],net_ticks=sum(v for _,v in outcomes),positive=sum(v>0 for _,v in outcomes))
        return result
    for k in range(4,8):
        start,end=cutoff*k//8,cutoff*(k+1)//8
        if start<30 or end-start<12: continue
        split=start*3//4
        inner_train=partition(0,split-1,rows[split].start_ns)
        inner_val=partition(split,start-1,rows[start].start_ns)
        train=partition(0,start-1,rows[start].start_ns)
        val=partition(start,end-1,rows[end].start_ns)
        fold=dict(train=len(train),validation=len(val),train_classes=dict(Counter(s.target for s in train)),validation_classes=dict(Counter(s.target for s in val)),selected="flat",candidates=[])
        inner=fit_balanced(inner_train)
        model=fit_balanced(train)
        pred=[0]*len(val)
        if inner is not None and model is not None and len(inner_val)>=10 and len(val)>=10:
            votes=[inner.votes(s.inputs) for s in inner_val]
            eligible=[]
            for threshold in THRESHOLDS:
                result=report(inner_val,[gate(v,threshold) for v in votes])
                worst=min(r["net_ticks"] for r in result.values())
                ok=worst>0 and all(r["signals"]>=5 for r in result.values())
                fold["candidates"].append(dict(threshold=str(threshold),eligible=ok,results=result))
                if ok: eligible.append((worst,threshold))
            if eligible:
                _,threshold=max(eligible)
                fold["selected"]=str(threshold)
                pred=[gate(model.votes(s.inputs),threshold) for s in val]
            fold["ungated"]=report(val,[model.predict(s.inputs) for s in val])
        else:
            fold["reason"]="insufficient classes or validation"
        fold["filtered"]=report(val,pred)
        folds.append(fold)
    return dict(windows=len(rows),reserved_holdout=len(rows)-cutoff,folds=folds)

def main():
    self_test()
    root=Path("b3-data")
    items=[r for r in json.loads((root/"pretrade-candidates.json").read_text()) if r["symbol"]=="WINJ25"]
    if not items: raise ValueError("WINJ25 unavailable")
    quotes={}
    for r in items:
        if r["quote_scope"]!="previous_packet" or r["aggressor_verified"] is not False: raise ValueError("Unexpected schema")
        q=(r["sequence"],r["bid_ticks"],r["ask_ticks"])
        if q[0] in quotes and quotes[q[0]]!=q: raise ValueError("Conflicting quote")
        if 0<q[1]<q[2]: quotes[q[0]]=q
    path=QuotePath(sorted(quotes.values()))
    results={}
    for size in (100,200):
        for mode in ("dynamic","fusion"):
            if mode=="fusion" and not all("prior_ofi" in r and "liquidity_features" in r for r in items): continue
            rows=samples(items,size,mode)
            for gain,stop in CONFIGS:
                results[f"{mode}/{size}/{gain}:{stop}"]=experiment(rows,path,gain,stop)
    result=dict(symbol="WINJ25",fee_ticks=FEE,barriers_gross=True,quote_scope="sparse prepacket, gain capped, stop overshoot retained, timeout crossed; no verified fills or portfolio simulation",training_approved=False,live_approved=False,final_test_used=False,results=results)
    (root/"win-barrier-report.json").write_text(json.dumps(result,indent=2))
    print("BARRIER_SUMMARY "+json.dumps(result,separators=(",",":")))

if __name__=="__main__": main()
