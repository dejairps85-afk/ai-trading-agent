"""WIN fee correction: 1 tick per completed round trip, spread separate.
Historical two-tick experiments remain immutable. Same-capture exploration only.
"""
import json
from bisect import bisect_left
from collections import Counter
from pathlib import Path
from types import SimpleNamespace
from scripts.b3_win_exit_sweep import PAIRS, EVENTS, SECONDS, evaluate, clock_limit, partition
from scripts.b3_win_entry_features import windows
from scripts.b3_win_adaptive_exit import Market, MAX_HORIZON, DELAYS, report, FEE as OLD_FEE
from scripts.b3_win_deep_barrier_training import fit_balanced, gate, THRESHOLDS

FEE=1

def reprice(outcome):
    if outcome is None: return None
    reason,net,exit_index=outcome
    return reason,net+OLD_FEE-FEE,exit_index

def corrected(rows):
    out=[]
    for s in rows:
        marks={k:reprice(v) for k,v in s.marks.items()}
        winners=[d for d in (-1,1) if marks[d,1][1]>0]
        out.append(SimpleNamespace(**{**vars(s),"marks":marks,"target":winners[0] if len(winners)==1 else 0}))
    return out

def arms_for(clock):
    if clock:
        return ([(f"seconds_{h}_stop50",h,None,10) for h in SECONDS]+
                [(f"seconds_{h}_pure",h,None,None) for h in SECONDS]+
                [(f"70_35_seconds_{h}",h,14,7) for h in SECONDS])
    return ([(f"fixed_{g}_{s}",MAX_HORIZON,g//5,s//5) for g,s in PAIRS]+
            [(f"events_{h}_stop50",h,None,10) for h in EVENTS]+
            [(f"events_{h}_pure",h,None,None) for h in EVENTS]+
            [(f"70_35_timeout_{h}",h,14,7) for h in EVENTS[:-1]])

def run_family(market,rows,prior,sweep,times=None):
    folds=[]
    for f,k in enumerate((2,3)):
        start,end=len(rows)*k//4,len(rows)*(k+1)//4
        split=start*2//3
        boundary=lambda i:bisect_left(market.seq,rows[i].start_ns) if i<len(rows) else len(market.seq)
        old_train=partition(market,rows,0,start,boundary(start))
        old_val=partition(market,rows,start,end,boundary(end))
        p=prior["folds"][f]
        if len(old_train)!=p["train"] or len(old_val)!=p["validation"] or {str(k):v for k,v in Counter(s.target for s in old_train).items()}!=p["train_classes"]:
            raise ValueError("Historical partition mismatch")
        old_model=fit_balanced(old_train)
        train,val=corrected(old_train),corrected(old_val)
        inner_train=corrected(partition(market,rows,0,split,boundary(split)))
        inner_val=corrected(partition(market,rows,split,start,boundary(start)))
        model,inner=fit_balanced(train),fit_balanced(inner_train)
        if any(m is None for m in (old_model,model,inner)): raise ValueError("Insufficient classes")
        votes=[inner.votes(s.inputs) for s in inner_val]
        choices=[]
        calibration=[]
        for threshold in THRESHOLDS:
            q=report(inner_val,[gate(v,threshold) for v in votes],lambda s,d,delay:s.marks[d,delay])
            worst=min(v["net_ticks"] for v in q.values())
            ok=worst>0 and all(v["signals"]>=5 for v in q.values())
            calibration.append(dict(threshold=str(threshold),eligible=ok,markout=q))
            if ok: choices.append((worst,threshold))
        threshold=max(choices)[1] if choices else None
        if times is not None:
            val=[s for s in val if all(clock_limit(market,s,d,max(SECONDS),times) is not None for d in DELAYS)]
        if len(val)!=sweep["folds"][f]["validation"]: raise ValueError("Sweep eligibility mismatch")
        old_pred=[old_model.predict(s.inputs) for s in val]
        pred=[model.predict(s.inputs) for s in val]
        filtered=[gate(model.votes(s.inputs),threshold) if threshold is not None else 0 for s in val]
        result={}
        for name,h,g,stop in arms_for(times is not None):
            def legacy(s,d,delay):
                if times is None:
                    bounds=market.bounds(s,delay,h,s.boundary)
                    j=bounds[1] if bounds else None
                else: j=clock_limit(market,s,delay,h,times)
                return evaluate(market,s,d,delay,j,g,stop) if j is not None else None
            old=report(val,old_pred,legacy)
            if old!=sweep["folds"][f]["arms"][name]: raise ValueError("Historical sweep mismatch "+name)
            def outcome(s,d,delay): return reprice(legacy(s,d,delay))
            repriced=report(val,old_pred,outcome)
            for delay,q in repriced.items():
                if q["signals"]!=old[delay]["signals"] or q["net_ticks"]!=old[delay]["net_ticks"]+q["signals"]:
                    raise ValueError("Fee reconciliation mismatch")
            result[name]=dict(repriced=repriced,retrained=report(val,pred,outcome),filtered=report(val,filtered,outcome))
        folds.append(dict(train=len(train),validation=len(val),train_classes=dict(Counter(s.target for s in train)),
                          selected=str(threshold) if threshold is not None else "flat",
                          calibration=calibration,arms=result))
    return folds

def main():
    assert OLD_FEE==2 and FEE==1
    assert reprice(("gain",12,3))==("gain",13,3)
    assert reprice(("stop",-9,3))==("stop",-8,3)
    root=Path("b3-data")
    prior=json.loads(Path("prior-report/win-entry-features-report.json").read_text())
    items=[r for r in json.loads((root/"pretrade-candidates.json").read_text()) if r["symbol"]=="WINJ25" and r["sequence"]<prior["cutoff_exclusive"]]
    market=Market(items)
    if len(items)!=prior["pretrade_rows"]: raise ValueError("Source mismatch")
    clock=json.loads(Path("clock/win-capture-clock.json").read_text())
    expected=json.loads((root/"incremental.zip.integrity.json").read_text())["sha256"]
    if clock["source_sha256"]!=expected or clock["cutoff_exclusive"]!=prior["cutoff_exclusive"]: raise ValueError("Clock mismatch")
    mapping=dict(clock["sequence_ns"])
    times=[mapping[s] for s in market.seq]
    if any(y<x for x,y in zip(times,times[1:])): raise ValueError("Clock regression")
    rows=windows(items)
    result=dict(fee_ticks=FEE,historical_fee_ticks=OLD_FEE,fee_brl_per_contract_round_trip=1,
                spread_separate=True,training_approved=False,live_approved=False,final_test_used=False,
                independent_session=False,source_run=47248727777,pretrade_rows=len(items),families={})
    for family,t in (("event",None),("seconds",times)):
        sweep=json.loads(Path(family+"/win-exit-sweep.json").read_text())
        folds=run_family(market,rows,prior,sweep,t)
        result["families"][family]=folds
        for i,f in enumerate(folds):
            print("FEE_ONE_RESULT "+json.dumps(dict(family=family,fold=i,**f),separators=(",",":")))
    Path("win-one-tick-fee-report.json").write_text(json.dumps(result,indent=2))

if __name__=="__main__": main()
