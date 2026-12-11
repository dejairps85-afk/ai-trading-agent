"""Offline MBO challenger: fit new prefix, calibrate next prefix, evaluate later prefix; reserve last quarter."""
import json
from pathlib import Path
from fractions import Fraction
from scripts.b3_win_v3_net_entry import prepare,label,restore,outcome,prior,digest
from scripts.b3_win_extended_v2_transfer import load,fit_record
from scripts.b3_win_deep_barrier_training import DELAYS,THRESHOLDS,gate
from scripts.b3_win_adaptive_exit import report

from scripts.b3_win_flow_dynamics import windows
from scripts.b3_win_adaptive_exit import Market
from scripts.b3_win_exit_sweep import partition

def prepare(items):
    m=Market(items); w=windows(items)
    return partition(m,w,0,len(w),len(m.seq))

def main():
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
    record=fit_record(train); model=restore(record)
    candidates=[]
    for t in THRESHOLDS:
        q=report(cal,[gate(model.votes(s.inputs),t) for s in cal],lambda s,d,k:outcome(s,d,k,fee=2))
        worst=min(z["net_ticks"] for z in q.values())
        if worst>0 and all(z["signals"]>=5 for z in q.values()): candidates.append((worst,t))
    selected=max(candidates)[1] if candidates else None
    frozen=dict(model=record,selected=str(selected) if selected is not None else "flat",cutoffs=[a,b,c],feature_count=19,source_hashes=h,live_approved=False,training_approved=False)
    p=Path("win-mbo-challenger.json");p.write_text(json.dumps(frozen,sort_keys=True))
    preds={"flat":[0]*len(val),"always_buy":[1]*len(val),"always_sell":[-1]*len(val),"challenger":[model.predict(s.inputs) for s in val],"challenger_filtered":[gate(model.votes(s.inputs),selected) if selected is not None else 0 for s in val]}
    for name,r in old["models"].items(): preds[name]=[restore(r).predict(s.inputs[:8]) for s in val]
    result=dict(model_sha256=digest(p),train=len(train),calibration=len(cal),validation=len(val),classes=record["classes"],selected=frozen["selected"],reused_validation=True,same_capture=True,independent_session=False,reserve_sequences=sum(x>=c for x in seq),results={})
    for g,stop in ((16,8),(20,15),(30,15)):
        result["results"][f"{5*g}/{5*stop}"]={f"{name}/fee{fee}":report(val,pred,lambda s,d,k:outcome(s,d,k,g,stop,fee)) for name,pred in preds.items() for fee in (1,2)}
    Path("win-mbo-challenger-report.json").write_text(json.dumps(result,indent=2))
    print("MBO_CHALLENGER "+json.dumps(result))
if __name__=="__main__": main()
