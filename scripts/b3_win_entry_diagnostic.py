"""Explain losses in the already evaluated adaptive experiment, without selecting new models."""
import json
from bisect import bisect_left
from collections import Counter
from pathlib import Path
from types import SimpleNamespace
from scripts.b3_win_adaptive_exit import Market, LOOKBACK, MAX_HORIZON, ENTRY_HORIZON, DELAYS, FEE
from scripts.b3_win_deep_barrier_training import fit_balanced
from scripts.b3_book_training import samples

def decomposition(market,i,j,d):
    _,b,a=market.path.quotes[i]
    _,eb,ea=market.path.quotes[j]
    # Work in half-ticks to preserve exact midpoint arithmetic.
    movement2=d*((eb+ea)-(b+a))
    spread2=(a-b)+(ea-eb)
    return movement2,spread2,movement2-spread2-2*FEE

def quantile(values,p):
    if not values: return None
    return sorted(values)[(len(values)*p+99)//100-1]

def diagnostic(market,rows,pred,arm,delay):
    lock=-1
    records=[]
    for s,d in zip(rows,pred):
        if not d or s.end_ns-1<=lock: continue
        if arm=="short_markout":
            t=market.markout(s,d,delay,s.boundary)
        else:
            t=market.outcome(s,d,delay,s.boundary,arm)
        if t is None: raise ValueError("Unpurged diagnostic")
        reason,net,j=t
        i=bisect_left(market.seq,s.end_ns-1+delay)
        lock=market.seq[j]
        movement2,spread2,actual2=decomposition(market,i,j,d)
        if arm in ("short_markout","flow_exit") and actual2!=2*net:
            raise ValueError("Net decomposition mismatch")
        _,b,a=market.path.quotes[i]
        entry=a if d==1 else b
        gross=[q[1]-entry if d==1 else entry-q[2] for q in market.path.quotes[i:j+1]]
        # This is observed quote excursion, not the full executable path.
        records.append(dict(direction=d,reason=reason,net=net,mid2=movement2,spread2=spread2,
                            duration=j-i,channel_duration=market.seq[j]-market.seq[i],
                            favorable=max(gross),adverse=min(gross)))
    n=len(records)
    return dict(signals=n,positive=sum(r["net"]>0 for r in records),
                buy=sum(r["direction"]==1 for r in records),
                sell=sum(r["direction"]==-1 for r in records),
                net_ticks=sum(r["net"] for r in records),
                midpoint_move_ticks=sum(r["mid2"] for r in records)/2,
                spread_cost_ticks=sum(r["spread2"] for r in records)/2,
                assumed_fee_ticks=n*FEE,
                midpoint_positive=sum(r["mid2"]>0 for r in records),
                executable_gross_positive=sum(r["mid2"]>r["spread2"] for r in records),
                exit_reasons=dict(Counter(r["reason"] for r in records)),
                duration_packets={str(p):quantile([r["duration"] for r in records],p) for p in (50,90,99)},
                channel_duration={str(p):quantile([r["channel_duration"] for r in records],p) for p in (50,90,99)},
                favorable_excursion_ticks={str(p):quantile([r["favorable"] for r in records],p) for p in (50,90,99)},
                adverse_excursion_ticks={str(p):quantile([r["adverse"] for r in records],p) for p in (50,90,99)})

def experiment(market,rows):
    def partition(lo,hi,boundary):
        out=[]
        for s in rows[lo:hi]:
            if any(market.bounds(s,delay,MAX_HORIZON,boundary) is None for delay in DELAYS): continue
            marks={(d,delay):market.markout(s,d,delay,boundary) for d in (-1,1) for delay in DELAYS}
            if any(v is None for v in marks.values()): continue
            wins=[d for d in (-1,1) if marks[d,1][1]>0]
            out.append(SimpleNamespace(**{**vars(s),"target":wins[0] if len(wins)==1 else 0,
                                        "boundary":boundary}))
        return out
    folds=[]
    for k in (2,3):
        start,end=len(rows)*k//4,len(rows)*(k+1)//4
        boundary=lambda i:bisect_left(market.seq,rows[i].start_ns) if i<len(rows) else len(market.seq)
        train=partition(0,start,boundary(start))
        val=partition(start,end,boundary(end))
        model=fit_balanced(train)
        if model is None:
            folds.append(dict(reason="insufficient classes"));continue
        pred=[model.predict(s.inputs) for s in val]
        folds.append(dict(train=len(train),validation=len(val),predicted=dict(Counter(pred)),
                          arms={arm:{str(delay):diagnostic(market,val,pred,arm,delay) for delay in DELAYS}
                                for arm in ("short_markout","flow_exit")}))
    return folds

def self_test():
    from scripts.b3_win_deep_barrier_training import QuotePath
    m=SimpleNamespace(path=QuotePath([(1,100,102),(2,105,107)]))
    assert decomposition(m,0,1,1)==(10,4,2)
    assert decomposition(m,0,1,-1)==(-10,4,-18)
    assert quantile([2,1,3,4],50)==2
    assert quantile([],50) is None

def main():
    self_test()
    root=Path("b3-data")
    meta=json.loads((root/"candidate-replay.json").read_text())
    if meta.get("reference_run")!=47200363670 or meta.get("overlap_sequence_count")!=0:
        raise ValueError("Unexpected source provenance")
    prior=json.loads(Path("prior-report/win-adaptive-exit-report.json").read_text())
    items=[r for r in json.loads((root/"pretrade-candidates.json").read_text()) if r["symbol"]=="WINJ25"]
    items=[r for r in items if r["sequence"]<prior["cutoff_exclusive"]]
    market=Market(items)
    if len(items)!=prior["pretrade_rows"] or len(market.seq)!=prior["unique_sequences"]:
        raise ValueError("Prior experiment data mismatch")
    result=dict(source_run=47210881947,prior_run=47245999751,rows=len(items),
                cutoff_exclusive=prior["cutoff_exclusive"],same_capture=True,
                training_approved=False,live_approved=False,final_test_used=False,
                results={})
    for mode in ("dynamic","fusion"):
        folds=experiment(market,samples(items,LOOKBACK,mode))
        previous=prior["results"][mode]
        if len(folds)!=len(previous): raise ValueError("Fold mismatch")
        for f,p in zip(folds,previous):
            for arm in ("short_markout","flow_exit"):
                for d in DELAYS:
                    a=f["arms"][arm][str(d)]
                    b=p["arms"][arm]["ungated"][str(d)]
                    if any(a[key]!=b[key] for key in ("signals","net_ticks","positive")):
                        raise ValueError("Prior result not reproduced")
        result["results"][mode]=folds
        print("ENTRY_DIAGNOSTIC "+json.dumps(dict(mode=mode,folds=folds),separators=(",",":")))
    Path("win-entry-diagnostic.json").write_text(json.dumps(result,indent=2))
    print("ENTRY_DIAGNOSTIC_SOURCE "+json.dumps({k:v for k,v in result.items() if k!="results"}))

if __name__=="__main__": main()
