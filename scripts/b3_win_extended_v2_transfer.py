"""Freeze prior V2 and larger-prefix V2; compare on new nonoverlapping WIN replay."""
import argparse
import hashlib
import json
from bisect import bisect_left
from collections import Counter
from pathlib import Path
from scripts.b3_win_entry_features import windows
from scripts.b3_win_exit_sweep import partition, evaluate
from scripts.b3_win_adaptive_exit import Market, MAX_HORIZON, report
from scripts.b3_win_deep_barrier_training import fit_balanced
from scripts.b3_win_frozen_transfer import encode, decode
from futures_lab.research_forest import Forest

def load(root,cutoff=None):
    meta=json.loads((root/"candidate-replay.json").read_text())
    hashes={n:json.loads((root/(n+".integrity.json")).read_text())["sha256"] for n in ("snapshot.zip","incremental.zip","templates.zip")}
    all_rows=[r for r in json.loads((root/"pretrade-candidates.json").read_text()) if r["symbol"]=="WINJ25"]
    items=[r for r in all_rows if cutoff is None or r["sequence"]<cutoff]
    if not items: raise ValueError("Empty segment")
    return items,hashes,meta,max(r["sequence"] for r in all_rows)

def fit_record(train):
    model=fit_balanced(train)
    if model is None: raise ValueError("Insufficient training classes")
    trees=[encode(t) for t in model.trees]
    restored=Forest(tuple(decode(t) for t in trees))
    if any(model.votes(s.inputs)!=restored.votes(s.inputs) for s in train):
        raise ValueError("Serialization mismatch")
    return dict(trees=trees,train=len(train),classes=dict(Counter(s.target for s in train)))

def freeze():
    prior=json.loads(Path("prior-report/win-entry-features-report.json").read_text())
    deep,hashes,meta,last=load(Path("deep-replay"),prior["cutoff_exclusive"])
    if len(deep)!=prior["pretrade_rows"]: raise ValueError("Prior source mismatch")
    market=Market(deep)
    rows=windows(deep)
    start=len(rows)*3//4
    legacy=partition(market,rows,0,start,bisect_left(market.seq,rows[start].start_ns))
    p=prior["folds"][1]
    if len(legacy)!=p["train"] or {str(k):v for k,v in Counter(s.target for s in legacy).items()}!=p["train_classes"]:
        raise ValueError("Prior V2 mismatch")
    expanded=[]
    last_seq=-1
    for root in ("first-replay","reference-replay","deep-replay"):
        items,h,m,_=load(Path(root),prior["cutoff_exclusive"] if root=="deep-replay" else None)
        if h!=hashes or min(r["sequence"] for r in items)<=last_seq: raise ValueError("Training segment mismatch")
        last_seq=max(r["sequence"] for r in items)
        mk=Market(items)
        w=windows(items)
        expanded.extend(partition(mk,w,0,len(w),len(mk.seq)))
    rec=dict(hashes=hashes,last_source_sequence=last,boundary=meta["results"]["WINJ25"]["boundary"],
             cutoff=prior["cutoff_exclusive"],label_fee_ticks=2,evaluation_fee_ticks=1,
             selected="flat",models={"legacy":fit_record(legacy),"expanded":fit_record(expanded)})
    output=Path("win-v2-frozen.json")
    output.write_text(json.dumps(rec,sort_keys=True,separators=(",",":")))
    print("WIN_V2_FREEZE "+json.dumps({**rec,"models":{k:{x:y for x,y in v.items() if x!="trees"} for k,v in rec["models"].items()}}))
    print("WIN_V2_SHA256 "+hashlib.sha256(output.read_bytes()).hexdigest())

def transfer():
    frozen=Path("frozen/win-v2-frozen.json")
    rec=json.loads(frozen.read_text())
    items,hashes,meta,last=load(Path("b3-data"))
    if hashes!=rec["hashes"] or meta.get("reference_run")!=47210881947 or meta.get("warmup_packets")!=2000000 or meta.get("overlap_sequence_count")!=0:
        raise ValueError("Unexpected replay identity")
    if meta["results"]["WINJ25"]["boundary"]!=rec["boundary"] or min(r["sequence"] for r in items)<=rec["last_source_sequence"]:
        raise ValueError("Overlap or snapshot mismatch")
    seq=sorted({r["sequence"] for r in items})
    if len(seq)<5000: raise ValueError("Insufficient new observations")
    cutoff=seq[len(seq)*3//4]
    mk=Market([r for r in items if r["sequence"]<cutoff])
    w=windows([r for r in items if r["sequence"]<cutoff])
    val=partition(mk,w,0,len(w),len(mk.seq))
    result=dict(frozen_sha256=hashlib.sha256(frozen.read_bytes()).hexdigest(),
                source_rows=len(items),validation=len(val),cutoff_exclusive=cutoff,
                reserve_sequences=len(seq)-len(mk.seq),same_capture=True,independent_session=False,
                training_approved=False,live_approved=False,final_test_used=False,results={})
    predictions={"flat":[0]*len(val),"always_buy":[1]*len(val),"always_sell":[-1]*len(val)}
    for name,record in rec["models"].items():
        forest=Forest(tuple(decode(t) for t in record["trees"]))
        predictions[name]=[forest.predict(s.inputs) for s in val]
    for gain,stop in ((16,8),(20,15),(30,15)):
        arms={}
        for name,pred in predictions.items():
            for fee in (1,2):
                def outcome(s,d,delay):
                    bounds=mk.bounds(s,delay,MAX_HORIZON,s.boundary)
                    reason,net,j=evaluate(mk,s,d,delay,bounds[1],gain,stop)
                    return reason,net+2-fee,j
                arms[f"{name}/fee{fee}"]=report(val,pred,outcome)
        result["results"][f"{gain*5}/{stop*5}"]=arms
    Path("win-v2-transfer.json").write_text(json.dumps(result,indent=2))
    print("WIN_V2_TRANSFER "+json.dumps(result,separators=(",",":")))

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("mode",choices=("freeze","transfer"))
    if p.parse_args().mode=="freeze": freeze()
    else: transfer()
