"""Matched temporal ablation on new timestamped segment; reserve final quarter."""
import json
from pathlib import Path
from fractions import Fraction
from types import SimpleNamespace
from scripts.b3_win_mbo_absorption_challenger import prepare,fit26
from scripts.b3_win_v3_net_entry import label,outcome
from scripts.b3_win_extended_v2_transfer import load
from scripts.b3_win_adaptive_exit import report
from scripts.b3_win_deep_barrier_training import gate,THRESHOLDS
from scripts.b3_win_temporal_features import features,self_test
from scripts.b3_win_mbo_temporal_forest import fit51

def main():
    self_test()
    root=Path("b3-data")
    rows,h,m,_=load(root)
    if m.get("reference_run")!=48068706658 or m.get("warmup_packets")!=5750000 or m.get("overlap_sequence_count")!=0 or min(r["sequence"] for r in rows)<=5768851: raise ValueError("Provenance mismatch")
    seq=sorted({r["sequence"] for r in rows})
    a,b,c=[seq[len(seq)*n//100] for n in (40,55,75)]
    def split(lo,hi):
        rs=[r for r in rows if lo<=r["sequence"]<hi]
        fs=features(rs)
        mapping={r["sequence"]:v for r,v in zip(rs,fs)}
        return [SimpleNamespace(**{**vars(s),"inputs":s.inputs+mapping[s.end_ns-1]}) for s in prepare(rs)]
    train=label(split(seq[0],a));cal=split(a,b);val=split(b,c)
    if min(len(train),len(cal),len(val))<20: raise ValueError("Insufficient windows")
    preds={"flat":[0]*len(val),"always_buy":[1]*len(val),"always_sell":[-1]*len(val)}
    records={}
    for name,n,fit in (("control26",26,fit26),("temporal51",51,fit51)):
        record,model=fit([SimpleNamespace(**{**vars(s),"inputs":s.inputs[:n]}) for s in train])
        candidates=[]
        for t in THRESHOLDS:
            q=report(cal,[gate(model.votes(s.inputs[:n]),t) for s in cal],lambda s,d,k:outcome(s,d,k,fee=2))
            worst=min(z["net_ticks"] for z in q.values())
            if worst>0 and all(z["signals"]>=5 for z in q.values()): candidates.append((worst,t))
        selected=max(candidates)[1] if candidates else None
        records[name]=dict(model=record,selected=str(selected) if selected else "flat")
        preds[name]=[model.predict(s.inputs[:n]) for s in val]
        preds[name+"_filtered"]=[gate(model.votes(s.inputs[:n]),selected) if selected else 0 for s in val]
    result=dict(train=len(train),calibration=len(cal),validation=len(val),reserve_sequences=sum(x>=c for x in seq),same_capture=True,independent_session=False,live_approved=False,results={})
    for g,stop in ((16,8),(20,15),(30,15)):
        result["results"][f"{5*g}/{5*stop}"]={f"{name}/fee{fee}":report(val,pred,lambda s,d,k:outcome(s,d,k,g,stop,fee)) for name,pred in preds.items() for fee in (1,2)}
    Path("win-temporal-models.json").write_text(json.dumps(dict(models=records,source_hashes=h,cutoffs=[a,b,c],live_approved=False)))
    Path("win-temporal-report.json").write_text(json.dumps(result))
    print("TEMPORAL_REPORT "+json.dumps(result))
if __name__=="__main__": main()
