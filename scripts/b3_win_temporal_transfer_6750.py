"""Frozen V27 transfer on later same-capture segment, without retuning."""
import json
from pathlib import Path
from fractions import Fraction
from scripts.b3_win_mbo_absorption_challenger import prepare,FlowForest,decode26
from scripts.b3_win_mbo_temporal_forest import FlowForest as TemporalForest,decode51
from scripts.b3_win_temporal_features import features,timestamp
from scripts.b3_win_extended_v2_transfer import load
from scripts.b3_win_v3_net_entry import outcome
from scripts.b3_win_adaptive_exit import report
from types import SimpleNamespace

def main():
    frozen=json.loads(Path("frozen/win-temporal-models.json").read_text())
    rows,h,m,_=load(Path("b3-data"))
    if h!=frozen["source_hashes"] or m.get("reference_run")!=48096235619 or m.get("warmup_packets")!=6250000 or m.get("overlap_sequence_count")!=0 or min(r["sequence"] for r in rows)<=6268851: raise ValueError("Source mismatch")
    seq=sorted({r["sequence"] for r in rows})
    cutoff=seq[len(seq)*3//4]
    rows=[r for r in rows if r["sequence"]<cutoff]
    vectors=features(rows)
    mapping={r["sequence"]:v for r,v in zip(rows,vectors)}
    times={r["sequence"]:timestamp(r["sending_time"]) for r in rows}
    start=timestamp(rows[0]["sending_time"])
    val=[SimpleNamespace(**{**vars(s),"inputs":s.inputs+mapping[s.end_ns-1]}) for s in prepare(rows) if times[s.end_ns-1]-start>=1000]
    if not val: raise ValueError("No eligible windows")
    preds={"flat":[0]*len(val),"always_buy":[1]*len(val),"always_sell":[-1]*len(val)}
    for name,n,cls,decode in (("control26",26,FlowForest,decode26),("temporal51",51,TemporalForest,decode51)):
        model=cls(tuple(decode(t) for t in frozen["models"][name]["model"]["trees"]))
        preds[name]=[model.predict(s.inputs[:n]) for s in val]
    result=dict(validation=len(val),reserve_sequences=sum(x>=cutoff for x in seq),same_capture=True,independent_session=False,live_approved=False,retuned=False,results={})
    for g,stop in ((16,8),(20,15),(30,15)):
        result["results"][f"{5*g}/{5*stop}"]={f"{name}/fee{fee}":report(val,pred,lambda s,d,k:outcome(s,d,k,g,stop,fee)) for name,pred in preds.items() for fee in (1,2)}
    Path("win-temporal-transfer.json").write_text(json.dumps(result))
    print("TEMPORAL_TRANSFER "+json.dumps(result))
if __name__=="__main__": main()
