"""Entry target aligned with executable net return under multiple delay scenarios."""
import argparse,hashlib,json
from collections import Counter
from fractions import Fraction
from pathlib import Path
from types import SimpleNamespace
from scripts.b3_win_extended_v2_transfer import load,fit_record
from scripts.b3_win_entry_features import windows
from scripts.b3_win_exit_sweep import evaluate,partition
from scripts.b3_win_adaptive_exit import Market,MAX_HORIZON,report
from scripts.b3_win_deep_barrier_training import DELAYS,THRESHOLDS,gate
from scripts.b3_win_frozen_transfer import decode
from futures_lab.research_forest import Forest

GAIN,STOP=20,15
FROZEN_SHA="da07771a1a59a518d3d27ff69b9e1c91c15a1d9fcb0382e3705fe1c69bd647ae"
def digest(p): return hashlib.sha256(p.read_bytes()).hexdigest()
def outcome(s,d,delay,g=GAIN,stop=STOP,fee=1):
    bounds=s.market.bounds(s,delay,MAX_HORIZON,s.boundary)
    if bounds is None: raise ValueError("Unpurged outcome")
    reason,net,j=evaluate(s.market,s,d,delay,bounds[1],g,stop)
    return reason,net+2-fee,j

def target_from(scores):
    winners=[d for d in (-1,1) if min(scores[d])>0]
    return winners[0] if len(winners)==1 else 0

def prepare(items):
    m=Market(items);w=windows(items)
    return partition(m,w,0,len(w),len(m.seq))

def label(rows):
    return [SimpleNamespace(**{**vars(s),"target":target_from({d:[outcome(s,d,k,fee=2)[1] for k in DELAYS] for d in (-1,1)})}) for s in rows]

def restore(record): return Forest(tuple(decode(t) for t in record["trees"]))

def prior():
    path=Path("frozen/win-v2-frozen.json")
    if digest(path)!=FROZEN_SHA: raise ValueError("Frozen V2 changed")
    return json.loads(path.read_text())

def self_test():
    assert target_from({1:[1,2,1],-1:[-2,-1,-2]})==1
    assert target_from({1:[1,0,1],-1:[-2,-1,-2]})==0
    assert target_from({1:[1,2,1],-1:[1,1,1]})==0

def freeze():
    self_test()
    old=prior()
    train=[];last=-1
    for folder in ("first-replay","reference-replay","deep-replay"):
        items,h,_,_=load(Path(folder),old["cutoff"] if folder=="deep-replay" else None)
        if h!=old["hashes"] or min(r["sequence"] for r in items)<=last: raise ValueError("Training source mismatch")
        last=max(r["sequence"] for r in items)
        train.extend(label(prepare(items)))
    if len(train)!=old["models"]["expanded"]["train"]: raise ValueError("Training eligibility changed")
    model_record=fit_record(train);model=restore(model_record)
    items,h,m,last_cal=load(Path("calibration"),2190429)
    if h!=old["hashes"] or m.get("reference_run")!=47210881947 or min(r["sequence"] for r in items)<=old["last_source_sequence"]:
        raise ValueError("Calibration identity mismatch")
    cal=prepare(items)
    if len(cal)!=284: raise ValueError("Calibration count mismatch")
    votes=[model.votes(s.inputs) for s in cal]
    candidates=[];eligible=[]
    for threshold in THRESHOLDS:
        pred=[gate(v,threshold) for v in votes]
        q=report(cal,pred,lambda s,d,k:outcome(s,d,k,fee=2))
        worst=min(z["net_ticks"] for z in q.values())
        ok=worst>0 and all(z["signals"]>=5 for z in q.values())
        if ok: eligible.append((worst,threshold))
        candidates.append(dict(threshold=str(threshold),eligible=ok,fee2=q))
    rec=dict(model=model_record,selected=str(max(eligible)[1]) if eligible else "flat",
        calibration=candidates,calibration_rows=len(cal),last_prior_sequence=2268851,
        source_hashes=old["hashes"],old_model_sha=FROZEN_SHA,gain_ticks=GAIN,stop_ticks=STOP,
        label="unique direction positive net at every delay with two-tick stress cost",
        training_approved=False,live_approved=False,final_test_used=False)
    path=Path("win-v3-frozen.json");path.write_text(json.dumps(rec,sort_keys=True,separators=(",",":")))
    print("V3_FREEZE "+json.dumps({**rec,"model":{k:v for k,v in model_record.items() if k!="trees"},"sha256":digest(path)}))

def transfer():
    old=prior()
    path=Path("v3/win-v3-frozen.json");rec=json.loads(path.read_text())
    items,h,m,_=load(Path("b3-data"))
    if h!=rec["source_hashes"] or m.get("reference_run")!=47368522800 or m.get("warmup_packets")!=2250000 or m.get("overlap_sequence_count")!=0:
        raise ValueError("New segment provenance mismatch")
    if min(r["sequence"] for r in items)<=rec["last_prior_sequence"]: raise ValueError("Overlap")
    seq=sorted({r["sequence"] for r in items})
    if len(seq)<5000: raise ValueError("Insufficient new sequences")
    cutoff=seq[len(seq)*3//4]
    val=prepare([r for r in items if r["sequence"]<cutoff])
    if not val: raise ValueError("Empty evaluation")
    preds={"flat":[0]*len(val),"always_buy":[1]*len(val),"always_sell":[-1]*len(val)}
    for name,record in {**old["models"],"v3":rec["model"]}.items():
        model=restore(record)
        preds[name]=[model.predict(s.inputs) for s in val]
        if name=="v3":
            preds["v3_filtered"]=[0]*len(val) if rec["selected"]=="flat" else [gate(model.votes(s.inputs),Fraction(rec["selected"])) for s in val]
    result=dict(v3_sha256=digest(path),new_rows=len(items),validation=len(val),cutoff_exclusive=cutoff,
        reserve_sequences=len(seq)-sum(s<cutoff for s in seq),selected=rec["selected"],
        same_capture=True,independent_session=False,training_approved=False,live_approved=False,final_test_used=False,results={})
    for g,stop in ((16,8),(20,15),(30,15)):
        result["results"][f"{5*g}/{5*stop}"]={f"{name}/fee{fee}":report(val,pred,lambda s,d,k:outcome(s,d,k,g,stop,fee)) for name,pred in preds.items() for fee in (1,2)}
    Path("win-v3-transfer.json").write_text(json.dumps(result,indent=2))
    print("V3_TRANSFER "+json.dumps(result,separators=(",",":")))
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("mode",choices=("freeze","transfer"))
    if p.parse_args().mode=="freeze": freeze()
    else: transfer()
