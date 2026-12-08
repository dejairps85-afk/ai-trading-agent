import json
from pathlib import Path
from fractions import Fraction
from scripts.b3_win_mbo_flow_challenger_fixed import FlowForest,decode19
from scripts.b3_win_mbo_absorption_challenger import prepare,FlowForest as Forest26,decode26
from scripts.b3_win_v3_net_entry import prior,restore,outcome
from scripts.b3_win_extended_v2_transfer import load
from scripts.b3_win_adaptive_exit import report
from scripts.b3_win_deep_barrier_training import gate

def regime(model,x,threshold):
    side=model.predict(x)
    if side not in (-1,1): return 0
    if gate(model.votes(x),threshold)!=side: return 0
    # Directional depth persistence and net order flow must agree.
    # Removal counters include executions/repricing, not pure cancellations.
    if side*x[9]<=0 or side*x[11]<=0 or side*x[16]<=0: return 0
    return side

def main():
    old=prior()
    items,h,m,_=load(Path("b3-data"))
    if h!=old["hashes"] or m.get("reference_run")!=48055399423 or m.get("warmup_packets")!=5250000 or m.get("overlap_sequence_count")!=0 or min(r["sequence"] for r in items)<=5268851:
        raise ValueError("Replay provenance mismatch")
    seq=sorted({r["sequence"] for r in items})
    cutoff=seq[len(seq)*3//4]
    val=prepare([r for r in items if r["sequence"]<cutoff])
    if not val: raise ValueError("Empty evaluation")
    preds={"flat":[0]*len(val),"always_buy":[1]*len(val),"always_sell":[-1]*len(val)}
    for name,record in old["models"].items():
        model=restore(record)
        preds["v2_"+name]=[model.predict(s.inputs[:8]) for s in val]
    for name in ("small","expanded","flow","absorption"):
        rec=json.loads(Path(name,"win-mbo-challenger.json").read_text())
        if rec["source_hashes"]!=h or max(rec["cutoffs"])>=min(seq): raise ValueError("Model provenance mismatch")
        model=Forest26(tuple(decode26(t) for t in rec["model"]["trees"])) if name=="absorption" else FlowForest(tuple(decode19(t) for t in rec["model"]["trees"])) if name=="flow" else restore(rec["model"])
        inputs=[s.inputs if name=="absorption" else s.inputs[:19] if name=="flow" else s.inputs[:8] for s in val]
        preds[name]=[model.predict(x) for x in inputs]
        if name=="flow":
            for threshold in (Fraction(3,5),):
                preds["regime_"+str(threshold)]=[regime(model,x,threshold) for x in inputs]
        preds[name+"_filtered"]=[0]*len(val) if rec["selected"]=="flat" else [gate(model.votes(x),Fraction(rec["selected"])) for x in inputs]
    result=dict(validation=len(val),reserve_sequences=sum(x>=cutoff for x in seq),exploratory_reused_validation=True,same_capture=True,independent_session=False,live_approved=False,results={})
    for g,stop in ((16,8),(20,15),(30,15)):
        result["results"][f"{5*g}/{5*stop}"]={f"{name}/fee{fee}":report(val,pred,lambda s,d,k:outcome(s,d,k,g,stop,fee)) for name,pred in preds.items() for fee in (1,2)}
    Path("win-absorption-transfer-5750.json").write_text(json.dumps(result,indent=2))
    print("FRESH_TRANSFER "+json.dumps(result))
if __name__=="__main__": main()
