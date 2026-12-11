"""Frozen V29 diagnostic transfer; no fitting or live execution."""
import json,hashlib
from pathlib import Path
from fractions import Fraction
from scripts.b3_win_v29_training import split
from scripts.b3_win_deterministic_baseline import signal
from scripts.b3_win_extended_v2_transfer import load
from scripts.b3_win_mbo_temporal_forest import FlowForest,decode51
from scripts.b3_win_v28_specialists import decision
from scripts.b3_win_adaptive_exit import report
from scripts.b3_win_v3_net_entry import outcome

def absorption(x, regime):
    # Features 19/20: aggression without displacement; 21/22: replenishment proxies.
    # Fixed exploratory thresholds, not fitted to outcomes.
    if regime==1 and x[19]>=Fraction(1,2) and x[21]>=1 and x[24]<0:
        return -1
    if regime==-1 and x[20]>=Fraction(1,2) and x[22]>=1 and x[24]>0:
        return 1
    return 0

def main():
    raw=Path("frozen/v29-model.json").read_bytes()
    frozen=json.loads(raw)
    rows,h,m,_=load(Path("b3-data"))
    if h!=frozen["source_hashes"] or m.get("reference_run")!=48376172520 or m.get("warmup_packets")!=7250000 or m.get("overlap_sequence_count")!=0 or min(r["sequence"] for r in rows)<=7268851: raise ValueError("Provenance mismatch")
    if frozen["live_approved"] is not False or frozen["thresholds"]!={"1":"None","-1":"None"}: raise ValueError("Unexpected model")
    buy,sell=[FlowForest(tuple(decode51(t) for t in frozen[k])) for k in ("buy","sell")]
    if any(len(model.trees)!=25 for model in (buy,sell)): raise ValueError("Unexpected tree count")
    seq=sorted({r["sequence"] for r in rows})
    cut=seq[len(seq)*3//4]
    val=split([r for r in rows if r["sequence"]<cut])
    if len(val)<20: raise ValueError("Insufficient windows")
    t=Fraction(1,2)
    preds={"diagnostic50":[decision(s.inputs,s.regime,buy,sell,t,t) for s in val],"flat":[0]*len(val),"always_buy":[1]*len(val),"always_sell":[-1]*len(val)}
    preds["deterministic"]=[signal(s.inputs,s.regime) for s in val]
    preds["absorption_reversal"]=[absorption(s.inputs,s.regime) for s in val]
    result=dict(reused_development=True,validation=len(val),reserve_sequences=sum(x>=cut for x in seq),model_sha256=hashlib.sha256(raw).hexdigest(),same_capture=True,independent_session=False,retuned=False,live_approved=False,results={})
    result["results"]["100/75"]={f"{name}/fee{fee}":report(val,p,lambda s,d,k:outcome(s,d,k,20,15,fee)) for name,p in preds.items() for fee in (1,2)}
    Path("absorption-reversal-report.json").write_text(json.dumps(result))
    print("ABSORPTION_REVERSAL_REPORT "+json.dumps(result))
if __name__=="__main__": main()
