"""Exploratory specialist training; previously evaluated capture, no final reserve use."""
import json
from pathlib import Path
from types import SimpleNamespace
from fractions import Fraction
from scripts.b3_win_extended_v2_transfer import load
from scripts.b3_win_mbo_absorption_challenger import prepare
from scripts.b3_win_temporal_features import features,timestamp
from scripts.b3_win_v28_regime import regimes
from scripts.b3_win_v28_specialists import fit_specialist,decision
from scripts.b3_win_v3_net_entry import outcome
from scripts.b3_win_adaptive_exit import report
from scripts.b3_win_frozen_transfer import encode

def split(rows):
    f=features(rows); m={r["sequence"]:v for r,v in zip(rows,f)}
    reg=regimes(rows); times={r["sequence"]:timestamp(r["sending_time"]) for r in rows}
    start=timestamp(rows[0]["sending_time"])
    return [SimpleNamespace(**{**vars(s),"inputs":s.inputs+m[s.end_ns-1],"regime":reg[s.end_ns-1][1]}) for s in prepare(rows) if times[s.end_ns-1]-start>=5000]

def main():
    first,h,m,_=load(Path("first"))
    second,h2,m2,_=load(Path("second"))
    if h!=h2 or m.get("warmup_packets")!=5750000 or m2.get("warmup_packets")!=6250000 or max(r["sequence"] for r in first)>=min(r["sequence"] for r in second): raise ValueError("Provenance mismatch")
    third,h3,m3,_=load(Path("third"))
    if h3!=h or m3.get("warmup_packets")!=6750000 or max(r["sequence"] for r in second)>=min(r["sequence"] for r in third): raise ValueError("Third provenance mismatch")
    seq=sorted({r["sequence"] for r in first})
    a=seq[len(seq)*3//4]
    seq2=sorted({r["sequence"] for r in second})
    b,c=[seq2[len(seq2)*n//100] for n in (55,75)]
    train=split([r for r in first if r["sequence"]<a])+split([r for r in second if r["sequence"]<b])
    cal=split([r for r in second if b<=r["sequence"]<c])
    seq3=sorted({r["sequence"] for r in third})
    cut=seq3[len(seq3)*3//4]
    val=split([r for r in third if r["sequence"]<cut])
    if min(len(train),len(cal),len(val))<20: raise ValueError("Insufficient windows")
    buy=fit_specialist(train,1); sell=fit_specialist(train,-1)
    thresholds={}
    for side in (1,-1):
        eligible=[]
        for t in map(Fraction,("0.5","0.6","0.7","0.8")):
            p=[decision(s.inputs,s.regime,buy,sell,t if side==1 else None,t if side==-1 else None) for s in cal]
            q=report(cal,p,lambda s,d,k:outcome(s,d,k,fee=2))
            worst=min(z["net_ticks"] for z in q.values())
            if worst>0 and min(z["signals"] for z in q.values())>=5: eligible.append((worst,t))
        thresholds[side]=max(eligible)[1] if eligible else None
    preds={"filtered":[decision(s.inputs,s.regime,buy,sell,thresholds[1],thresholds[-1]) for s in val],"diagnostic50":[decision(s.inputs,s.regime,buy,sell,Fraction(1,2),Fraction(1,2)) for s in val],"flat":[0]*len(val),"always_buy":[1]*len(val)}
    result=dict(train=len(train),calibration=len(cal),validation=len(val),thresholds={str(k):str(v) for k,v in thresholds.items()},same_capture=True,reused_validation=False,development_reused=True,independent_session=False,live_approved=False,results={})
    for g,stop in ((16,8),(20,15),(30,15)):
        result["results"][f"{5*g}/{5*stop}"]={f"{name}/fee{fee}":report(val,p,lambda s,d,k:outcome(s,d,k,g,stop,fee)) for name,p in preds.items() for fee in (1,2)}
    Path("v29-report.json").write_text(json.dumps(result))
    Path("v29-model.json").write_text(json.dumps(dict(buy=[encode(t) for t in buy.trees],sell=[encode(t) for t in sell.trees],thresholds=result["thresholds"],source_hashes=h,live_approved=False)))
    print("V29_REPORT "+json.dumps(result))
if __name__=="__main__": main()
