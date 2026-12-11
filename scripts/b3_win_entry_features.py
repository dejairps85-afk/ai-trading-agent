"""Causal absorption, exhaustion and failed-breakout proxies; offline ablation only."""
import json
from collections import defaultdict
from fractions import Fraction
from pathlib import Path
from types import SimpleNamespace
from scripts.b3_win_adaptive_exit import Market, LOOKBACK, experiment
from scripts.b3_book_training import samples
from futures_lab.research_absorption_proxy import absorption_features

def trade_pressure(rows):
    total=sum(r["quantity"] for r in rows)
    if total<=0: raise ValueError("Invalid volume")
    buy=sum(r["quantity"] for r in rows if r["inferred_side"]=="buy")
    sell=sum(r["quantity"] for r in rows if r["inferred_side"]=="sell")
    return Fraction(buy-sell,total),Fraction(buy+sell,total)

def feature_vector(blocks):
    """All inputs are from completed trade-bearing packets, no future prices."""
    if len(blocks)!=LOOKBACK or any(not b for b in blocks):
        raise ValueError("Expected complete causal window")
    early=[r for group in blocks[:LOOKBACK//2] for r in group]
    late=[r for group in blocks[LOOKBACK//2:] for r in group]
    rows=early+late
    delta,coverage=trade_pressure(rows)
    signs=[trade_pressure(g)[0] for g in blocks]
    persistence=Fraction(sum((v>0)-(v<0) for v in signs),len(signs))
    first,last=rows[0],rows[-1]
    depth=Fraction(sum(r["bid_quantity"]+r["ask_quantity"] for r in rows),len(rows))
    if depth<=0: raise ValueError("Invalid depth")
    flow=[Fraction(y-x)/depth for x,y in zip(first["prior_ofi"],last["prior_ofi"])]
    if len(flow)!=5: raise ValueError("Invalid OFI schema")
    buy_abs,sell_abs,ask_replen,bid_replen=absorption_features(rows)
    # Positive score means bid replenishment accompanying stalled selling.
    absorption=sell_abs*bid_replen-buy_abs*ask_replen
    early_delta,_=trade_pressure(early)
    late_delta,_=trade_pressure(late)
    exhaustion=early_delta-late_delta
    hi=max(r["price_ticks"] for r in early)
    lo=min(r["price_ticks"] for r in early)
    close=last["price_ticks"]
    broke_up=max(r["price_ticks"] for r in late)>hi
    broke_down=min(r["price_ticks"] for r in late)<lo
    # Positive score = failed downward break; negative = failed upward break.
    failed=int(broke_down and close>=lo)-int(broke_up and close<=hi)
    return (delta,coverage,persistence,flow[0],sum(flow[1:]),absorption,exhaustion,failed)

def windows(items):
    grouped=defaultdict(list)
    for r in items:
        grouped[r["sequence"]].append(r)
    seq=list(grouped)
    if seq!=sorted(seq): raise ValueError("Sequence regression")
    reference=samples(items,LOOKBACK,"fusion")
    result=[]
    for i,s in enumerate(reference):
        ids=seq[i*LOOKBACK:(i+1)*LOOKBACK]
        if len(ids)!=LOOKBACK or s.start_ns!=ids[0] or s.end_ns!=ids[-1]+1:
            raise ValueError("Feature alignment mismatch")
        result.append(SimpleNamespace(**{**vars(s),"inputs":feature_vector([grouped[x] for x in ids])}))
    return result

def check_fold(a,b):
    # JSON object keys are strings, while Counter uses integer class labels.
    for key in ("train","validation","inner_train","inner_validation"):
        if a[key]!=b[key]: raise ValueError("Unmatched fold "+key)
    def normalized(counts):
        out={}
        for label,n in counts.items():
            if str(label) not in ("-1","0","1") or type(n) is not int or n<0:
                raise ValueError("Invalid class histogram")
            key=int(label)
            if key in out: raise ValueError("Duplicate normalized class")
            out[key]=n
        return out
    if normalized(a["train_classes"])!=normalized(b["train_classes"]):
        raise ValueError("Unmatched fold train_classes")

def self_test():
    fold=dict(train=3,validation=2,inner_train=2,inner_validation=1,train_classes={-1:1,0:1,1:1})
    check_fold(fold,json.loads(json.dumps(fold)))
    try:
        check_fold(fold,{**fold,"train_classes":{"-1":2,"0":0,"1":1}})
    except ValueError:
        pass
    else:
        raise AssertionError("Different histogram accepted")
    keys=("added","increased","repriced_in","removed","decreased","repriced_out")
    def row(p,side):
        return dict(price_ticks=p,quantity=1,inferred_side=side,bid_quantity=10,ask_quantity=10,
                    prior_ofi=[0]*5,prior_flow={s:{k:0 for k in keys} for s in ("buy","sell")})
    base=[[row(100,"buy")] for _ in range(LOOKBACK)]
    assert feature_vector(base)==(1,1,1,0,0,0,0,0)
    false_up=[[row(100,"buy")] for _ in range(LOOKBACK)]
    false_up[30]=[row(102,"buy")]
    false_up[-1]=[row(100,"sell")]
    assert feature_vector(false_up)[-1]==-1
    false_down=[[row(100,"sell")] for _ in range(LOOKBACK)]
    false_down[30]=[row(98,"sell")]
    false_down[-1]=[row(100,"buy")]
    assert feature_vector(false_down)[-1]==1
    unknown=[[row(100,"unknown")] for _ in range(LOOKBACK)]
    assert feature_vector(unknown)[:3]==(0,0,0)

def main():
    self_test()
    root=Path("b3-data")
    prior=json.loads(Path("prior-report/win-adaptive-exit-report.json").read_text())
    meta=json.loads((root/"candidate-replay.json").read_text())
    if meta.get("reference_run")!=47200363670 or meta.get("overlap_sequence_count")!=0:
        raise ValueError("Unexpected provenance")
    items=[r for r in json.loads((root/"pretrade-candidates.json").read_text())
           if r["symbol"]=="WINJ25" and r["sequence"]<prior["cutoff_exclusive"]]
    market=Market(items)
    if len(items)!=prior["pretrade_rows"] or len(market.seq)!=prior["unique_sequences"]:
        raise ValueError("Prior sample mismatch")
    features=windows(items)
    folds=experiment(market,features)
    # Match the prior experiment exactly except for the feature vector.
    baseline=prior["results"]["fusion"]
    if len(folds)!=len(baseline): raise ValueError("Fold count mismatch")
    for a,b in zip(folds,baseline):
        check_fold(a,b)
    result=dict(source_run=47210881947,comparison_run=47245999751,
                pretrade_rows=len(items),windows=len(features),cutoff_exclusive=prior["cutoff_exclusive"],
                feature_names=["signed_trade_pressure","inferred_volume_coverage","packet_persistence",
                               "normalized_top_ofi","normalized_deep_ofi","absorption_proxy",
                               "early_minus_late_pressure","failed_breakout_proxy"],
                folds=folds,baseline_fusion=baseline,training_approved=False,live_approved=False,
                final_test_used=False,independent_session=False,
                caveat="Post-hoc exploratory ablation on previously evaluated capture; no institutional attribution, no verified fills or aggressor.")
    Path("win-entry-features-report.json").write_text(json.dumps(result,indent=2))
    print("ENTRY_FEATURES "+json.dumps({k:v for k,v in result.items() if k!="baseline_fusion"},separators=(",",":")))

if __name__=="__main__": main()
