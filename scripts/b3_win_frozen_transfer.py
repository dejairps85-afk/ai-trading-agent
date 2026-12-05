"""Frozen candidate transfer across disjoint chronological segments of one capture."""
import argparse
import hashlib
import json
from collections import Counter
from fractions import Fraction
from pathlib import Path
from types import SimpleNamespace

from futures_lab.research_forest import Forest
from scripts.b3_win_deep_barrier_training import (
    DELAYS, FEE, THRESHOLDS, QuotePath, extend_horizon, fit_balanced, gate, self_test,
)

GAIN, STOP, HORIZON = 14, 7, 2000
MODE = "dynamic"

def load(root, deep=False):
    meta=json.loads((root/"candidate-replay.json").read_text())
    if meta.get("reference_run")!=(47200363670 if deep else 47016558306):
        raise ValueError("Unexpected reference")
    if meta.get("overlap_sequence_count")!=0 or meta.get("independent_session") is not False:
        raise ValueError("Unexpected provenance")
    if deep and meta.get("first_reference_run")!=47016558306:
        raise ValueError("Missing earlier reference")
    rows=[r for r in json.loads((root/"pretrade-candidates.json").read_text()) if r["symbol"]=="WINJ25"]
    quotes={}
    for r in rows:
        if r["quote_scope"]!="previous_packet" or r["aggressor_verified"] is not False:
            raise ValueError("Unexpected quote schema")
        q=(r["sequence"],r["bid_ticks"],r["ask_ticks"])
        if q[0] in quotes and quotes[q[0]]!=q:
            raise ValueError("Conflicting quote")
        if 0<q[1]<q[2]: quotes[q[0]]=q
    if not rows or not quotes:
        raise ValueError("Missing WIN observations")
    hashes={name:json.loads((root/(name+".integrity.json")).read_text())["sha256"]
            for name in ("snapshot.zip","incremental.zip","templates.zip")}
    return rows,QuotePath(sorted(quotes.values())),hashes,meta["results"]["WINJ25"]["boundary"]

def labeled(rows,path,lo,hi,boundary):
    out=[]
    for s in rows[lo:hi]:
        outcomes={(d,delay):path.outcome(s,d,GAIN,STOP,delay,boundary)
                  for d in (-1,1) for delay in DELAYS}
        if any(v is None for v in outcomes.values()): continue
        winners=[d for d in (-1,1) if outcomes[d,1][0]=="gain"]
        target=winners[0] if len(winners)==1 else 0
        out.append(SimpleNamespace(**vars(s),target=target,outcomes=outcomes))
    return out

def evaluate(rows,pred):
    reports={}
    for delay in DELAYS:
        lock=-1
        outcomes=[]
        for s,d in zip(rows,pred):
            if d not in (-1,1) or s.end_ns-1<=lock: continue
            result=s.outcomes[d,delay]
            outcomes.append(result)
            lock=result[2]
        counts=Counter(t for t,_,_ in outcomes)
        pnl=[v for _,v,_ in outcomes]
        equity=peak=drawdown=0
        for v in pnl:
            equity+=v
            peak=max(peak,equity)
            drawdown=max(drawdown,peak-equity)
        reports[str(delay)]=dict(signals=len(pnl),gain=counts["gain"],stop=counts["stop"],
            timeout=counts["timeout"],positive=sum(v>0 for v in pnl),net_ticks=sum(pnl),
            gross_profit_ticks=sum(v for v in pnl if v>0),gross_loss_ticks=-sum(v for v in pnl if v<0),
            max_drawdown_ticks=drawdown)
    return reports

def encode(node):
    if isinstance(node,tuple):
        j,cut,left,right=node
        return [j,str(cut),encode(left),encode(right)]
    return node

def decode(node):
    if type(node) is int and node in (-1,0,1): return node
    j,cut,left,right=node
    if type(j) is not int or not 0<=j<8: raise ValueError("Invalid tree")
    return (j,Fraction(cut),decode(left),decode(right))

def freeze(root,output):
    items,path,hashes,boundary=load(root)
    rows=extend_horizon(items,MODE,HORIZON)
    split=len(rows)*3//5
    cutoff=len(rows)*4//5
    if not 0<split<cutoff<len(rows): raise ValueError("Insufficient windows")
    train=labeled(rows,path,0,split,rows[split].start_ns)
    calibration=labeled(rows,path,split,cutoff,rows[cutoff].start_ns)
    model=fit_balanced(train)
    record=dict(source_run=47200363670,hashes=hashes,boundary=boundary,
        last_source_sequence=max(r["sequence"] for r in items),mode=MODE,gain_ticks=GAIN,
        stop_ticks=STOP,horizon=HORIZON,fee_ticks=FEE,train=len(train),
        calibration=len(calibration),reserved_holdout=len(rows)-cutoff,
        train_classes=dict(Counter(s.target for s in train)),trees=None,selected="flat",candidates=[])
    if model is not None:
        record["trees"]=[encode(t) for t in model.trees]
        restored=Forest(tuple(decode(t) for t in record["trees"]))
        if any(restored.votes(s.inputs)!=model.votes(s.inputs) for s in calibration):
            raise ValueError("Frozen model roundtrip mismatch")
        votes=[model.votes(s.inputs) for s in calibration]
        eligible=[]
        for threshold in THRESHOLDS:
            report=evaluate(calibration,[gate(v,threshold) for v in votes])
            worst=min(r["net_ticks"] for r in report.values())
            ok=worst>0 and all(r["signals"]>=5 for r in report.values())
            record["candidates"].append(dict(threshold=str(threshold),eligible=ok,report=report))
            if ok: eligible.append((worst,threshold))
        if eligible: record["selected"]=str(max(eligible)[1])
    else:
        record["reason"]="insufficient training classes"
    output.write_text(json.dumps(record,sort_keys=True,separators=(",",":")))
    print("FROZEN_WIN "+json.dumps({k:v for k,v in record.items() if k!="trees"},separators=(",",":")))
    print("FROZEN_SHA256 "+hashlib.sha256(output.read_bytes()).hexdigest())

def transfer(root,frozen,output):
    record=json.loads(frozen.read_text())
    items,path,hashes,boundary=load(root,deep=True)
    if hashes!=record["hashes"] or boundary!=record["boundary"] or min(r["sequence"] for r in items)<=record["last_source_sequence"]:
        raise ValueError("Source mismatch or chronological overlap")
    if (record["mode"],record["gain_ticks"],record["stop_ticks"],record["horizon"],record["fee_ticks"])!=(MODE,GAIN,STOP,HORIZON,FEE):
        raise ValueError("Frozen settings mismatch")
    rows=extend_horizon(items,MODE,HORIZON)
    cutoff=len(rows)*4//5
    if not 0<cutoff<len(rows): raise ValueError("Insufficient transfer windows")
    val=labeled(rows,path,0,cutoff,rows[cutoff].start_ns)
    result=dict(frozen_sha256=hashlib.sha256(frozen.read_bytes()).hexdigest(),same_capture=True,
        independent_session=False,selected=record["selected"],windows=len(rows),validation=len(val),
        reserved_holdout=len(rows)-cutoff,classes=dict(Counter(s.target for s in val)),
        training_approved=False,live_approved=False,final_test_used=False,
        baselines={"flat":evaluate(val,[0]*len(val)),"always_buy":evaluate(val,[1]*len(val)),
                   "always_sell":evaluate(val,[-1]*len(val))})
    if record["trees"] is not None:
        model=Forest(tuple(decode(t) for t in record["trees"]))
        result["ungated"]=evaluate(val,[model.predict(s.inputs) for s in val])
        pred=[0]*len(val) if record["selected"]=="flat" else [gate(model.votes(s.inputs),Fraction(record["selected"])) for s in val]
        result["filtered"]=evaluate(val,pred)
    else:
        result["reason"]="no fitted source model"
    output.write_text(json.dumps(result,indent=2))
    print("WIN_TRANSFER "+json.dumps(result,separators=(",",":")))

if __name__=="__main__":
    self_test()
    parser=argparse.ArgumentParser()
    parser.add_argument("mode",choices=("freeze","transfer"))
    parser.add_argument("--root",type=Path,required=True)
    parser.add_argument("--frozen",type=Path,required=True)
    parser.add_argument("--output",type=Path)
    args=parser.parse_args()
    if args.mode=="freeze": freeze(args.root,args.frozen)
    else: transfer(args.root,args.frozen,args.output)
