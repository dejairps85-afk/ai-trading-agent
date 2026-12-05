"""Exit sensitivity with identical V2 entry forecasts; exploratory, no promotion."""
import json
from bisect import bisect_left
from collections import Counter
from pathlib import Path
from types import SimpleNamespace
from scripts.b3_win_entry_features import windows
from scripts.b3_win_adaptive_exit import Market, MAX_HORIZON, DELAYS, FEE, report
from scripts.b3_win_deep_barrier_training import fit_balanced, gate
from fractions import Fraction

# Points, all multiples of 5. Keep prior controls and include non-2:1 cases.
PAIRS=((20,20),(30,15),(30,30),(40,20),(50,25),(50,50),(60,30),(70,35),
       (70,50),(80,40),(100,50),(100,75),(120,60),(150,75))
EVENTS=(100,200,500,1000,2000)
SECONDS=(1,3,5,10,20,30)

def evaluate(market,s,d,delay,limit,gain,stop):
    i=bisect_left(market.seq,s.end_ns-1+delay)
    j=limit
    if j>=s.boundary or i>=j: return None
    _,b,a=market.path.quotes[i]
    entry=a if d==1 else b
    for k in range(i,j+1):
        _,b,a=market.path.quotes[k]
        gross=b-entry if d==1 else entry-a
        if stop is not None and gross<=-stop: return ("stop",gross-FEE,k)
        if gain is not None and gross>=gain: return ("gain",gain-FEE,k)
    return ("timeout",gross-FEE,j)

def clock_limit(market,s,delay,seconds,times):
    i=bisect_left(market.seq,s.end_ns-1+delay)
    if i>=len(times): return None
    trigger=bisect_left(times,times[i]+seconds*1000000000,i+1)
    if trigger>=len(times): return None
    j=bisect_left(market.seq,market.seq[trigger]+delay)
    if j>=s.boundary or j>=len(times): return None
    return j

def partition(market,rows,lo,hi,boundary):
    out=[]
    for s in rows[lo:hi]:
        if any(market.bounds(s,delay,MAX_HORIZON,boundary) is None for delay in DELAYS): continue
        marks={(d,delay):market.markout(s,d,delay,boundary) for d in (-1,1) for delay in DELAYS}
        if any(v is None for v in marks.values()): continue
        winners=[d for d in (-1,1) if marks[d,1][1]>0]
        out.append(SimpleNamespace(**{**vars(s),"target":winners[0] if len(winners)==1 else 0,
                        "market":market,"boundary":boundary,"marks":marks}))
    return out

def experiment(market,rows,prior,times=None):
    folds=[]
    arms=[(f"fixed_{g}_{s}",MAX_HORIZON,g//5,s//5) for g,s in PAIRS]
    arms += [(f"events_{h}_stop50",h,None,10) for h in EVENTS]
    arms += [(f"events_{h}_pure",h,None,None) for h in EVENTS]
    arms += [(f"70_35_timeout_{h}",h,14,7) for h in EVENTS[:-1]]
    if times is not None:
        arms=[(f"seconds_{h}_stop50",h,None,10) for h in SECONDS]
        arms += [(f"seconds_{h}_pure",h,None,None) for h in SECONDS]
        arms += [(f"70_35_seconds_{h}",h,14,7) for h in SECONDS]
    for f,k in enumerate((2,3)):
        start,end=len(rows)*k//4,len(rows)*(k+1)//4
        boundary=lambda i:bisect_left(market.seq,rows[i].start_ns) if i<len(rows) else len(market.seq)
        train=partition(market,rows,0,start,boundary(start))
        val=partition(market,rows,start,end,boundary(end))
        p=prior["folds"][f]
        if len(train)!=p["train"] or len(val)!=p["validation"] or {str(k):v for k,v in Counter(s.target for s in train).items()}!=p["train_classes"]:
            raise ValueError("Prior fold mismatch")
        model=fit_balanced(train)
        if model is None: raise ValueError("Prior model unavailable")
        raw=[model.predict(s.inputs) for s in val]
        # Exact reproducibility check on the original baseline, before clock eligibility filtering.
        for name in ("fixed_50_25","fixed_70_35","fixed_100_50","short_markout"):
            check=report(val,raw,lambda s,d,delay:s.marks[d,delay] if name=="short_markout" else market.outcome(s,d,delay,s.boundary,name))
            if check!=p["arms"][name]["ungated"]: raise ValueError("Original report mismatch "+name)
        if p["selected"]!="flat": raise ValueError("Unexpected prior gate")
        if times is not None:
            keep=[i for i,s in enumerate(val) if all(clock_limit(market,s,d,max(SECONDS),times) is not None for d in DELAYS)]
            val=[val[i] for i in keep]
            raw=[raw[i] for i in keep]
        results={}
        for name,h,g,stop in arms:
            def outcome(s,d,delay):
                if times is None:
                    bounds=market.bounds(s,delay,h,s.boundary)
                    if bounds is None: return None
                    j=bounds[1]
                else:
                    j=clock_limit(market,s,delay,h,times)
                    if j is None: return None
                return evaluate(market,s,d,delay,j,g,stop)
            results[name]=report(val,raw,outcome)
        folds.append(dict(train=len(train),validation=len(val),prior_gate="flat",arms=results))
    return folds

def self_test():
    from scripts.b3_win_deep_barrier_training import QuotePath
    m=SimpleNamespace(path=QuotePath([(1,100,101),(2,100,101),(3,111,112),(4,94,95),(5,99,100)]),seq=(1,2,3,4,5))
    s=SimpleNamespace(end_ns=2,boundary=5)
    assert evaluate(m,s,1,1,4,10,5)==("gain",8,2)
    assert evaluate(m,s,1,1,4,None,5)==("stop",-9,3)
    assert evaluate(m,s,1,1,4,None,None)==("timeout",-4,4)
    assert clock_limit(m,s,1,1,[0,1000000000,2000000000,3000000000,4000000000])==3

def main():
    self_test()
    import os
    root=Path("b3-data")
    prior=json.loads(Path("prior-report/win-entry-features-report.json").read_text())
    meta=json.loads((root/"candidate-replay.json").read_text())
    if meta.get("reference_run")!=47200363670 or meta.get("overlap_sequence_count")!=0: raise ValueError("Unexpected source")
    items=[r for r in json.loads((root/"pretrade-candidates.json").read_text())
           if r["symbol"]=="WINJ25" and r["sequence"]<prior["cutoff_exclusive"]]
    market=Market(items)
    if len(items)!=prior["pretrade_rows"]: raise ValueError("Prior source mismatch")
    times=None
    if os.environ.get("USE_CAPTURE_CLOCK")=="1":
        clock=json.loads(Path("clock/win-capture-clock.json").read_text())
        expected=json.loads((root/"incremental.zip.integrity.json").read_text())["sha256"]
        if clock["source_sha256"]!=expected or clock["cutoff_exclusive"]!=prior["cutoff_exclusive"]: raise ValueError("Clock source mismatch")
        mapping={s:t for s,t in clock["sequence_ns"]}
        times=[mapping[s] for s in market.seq]
        if any(y<x for x,y in zip(times,times[1:])): raise ValueError("Nonmonotonic capture clock")
    result=dict(source_run=47210881947,entry_run=47248031000,pretrade_rows=len(items),
                fee_ticks=FEE,clock="pcap_capture_not_exchange" if times is not None else "trade_bearing_packet_count",
                training_approved=False,live_approved=False,final_test_used=False,independent_session=False,
                caveat="Exploratory same-capture sweep; all prior confidence gates flat. Ungated hypothetical outcomes only; pure time has no protective stop and is diagnostic only. No verified fills.",
                folds=experiment(market,windows(items),prior,times))
    Path("win-exit-sweep.json").write_text(json.dumps(result,indent=2))
    for f,fold in enumerate(result["folds"]):
        print("EXIT_SWEEP "+json.dumps(dict(fold=f,**fold),separators=(",",":")))
    print("EXIT_SWEEP_SOURCE "+json.dumps({k:v for k,v in result.items() if k!="folds"}))

if __name__=="__main__": main()
