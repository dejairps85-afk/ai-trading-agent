"""Experimental fitting on candidate replay; no model promotion."""
import json
import math
from fractions import Fraction
from pathlib import Path
from collections import defaultdict
from types import SimpleNamespace
from futures_lab.research_benchmark import benchmark
from futures_lab.research_selective import evaluate_ensemble
from futures_lab.research_ensemble import fit_ensemble
from futures_lab.research_absorption_proxy import absorption_features

def selective_markout(model, train, val):
    # Choose agreement threshold on a separate, purged inner validation.
    split=int(len(train)*.75)
    if split<20 or len(train)-split<10:
        return dict(skipped="insufficient inner validation")
    inner=fit_ensemble(train[:split-1])
    def evaluate(m, rows, threshold):
        signed=[d.direction*s.future_delta_ticks for s in rows
                if (d:=m.decide(s.inputs,min_agreement=threshold)).direction in (-1,1)]
        return dict(signals=len(signed),gross_ticks=sum(signed),net_ticks=sum(signed)-len(signed))
    options=[]
    for threshold in (Fraction(3,4),Fraction(1)):
        result=evaluate(inner,train[split:],threshold)
        if result["signals"]>=10 and result["net_ticks"]>0:
            options.append((result["net_ticks"],threshold))
    if not options:
        return dict(policy="flat",signals=0,gross_ticks=0,net_ticks=0)
    _,threshold=max(options)
    return dict(policy=str(threshold),**evaluate(model,val,threshold))

def execution_report(quotes, rows, decisions, fold_boundary):
    from futures_lab.research_quote_execution import quote_crossing
    reports={}
    for delay in (1,5,20):
        fills=[]
        signals=0
        for sample,direction in zip(rows,decisions):
            if direction not in (-1,1): continue
            signals+=1
            fill=quote_crossing(quotes,sample.end_ns-1,sample.label_end_ns-1,direction,delay_packets=delay)
            if fill is not None and fill["exit_sequence"]<fold_boundary:
                fills.append(fill)
        gross=sum(f["gross_ticks"] for f in fills)
        reports[str(delay)]=dict(signals=signals,scenarios=len(fills),missing_or_outside_fold=signals-len(fills),gross_ticks=gross,net_ticks_sensitivity={str(fee):gross-fee*len(fills) for fee in (0,1,2,4)},fill_verified=False)
    return reports

def walk_forward(base, book, cutoff, quotes=None):
    folds=[]
    # Expanding training, disjoint validation, never enter reserved holdout.
    for i in range(4,8):
        start=cutoff*i//8
        end=cutoff*(i+1)//8
        if start<21 or end-start<11: continue
        fold=dict(start=start,end=end-1)
        for name,rows in [('trade_only',base),('with_book',book)]:
            train,val=rows[:start-1],rows[start:end-1]
            model=fit_ensemble(train)
            decisions=[model.decide(s.inputs,min_agreement=Fraction(3,4)).direction for s in val]
            signed=[d*s.future_delta_ticks for d,s in zip(decisions,val) if d in (-1,1)]
            # Endpoint markout, not executable PnL; no fill or latency assumptions.
            fold[name]=dict(benchmark=benchmark(train,val),ensemble=evaluate_ensemble(train,val),selective_cost_policy=selective_markout(model,train,val),markout=dict(signals=len(signed),gross_ticks=sum(signed),net_ticks_sensitivity={str(cost):sum(signed)-cost*len(signed) for cost in (0,1,2,4)}))
            if quotes is not None:
                fold[name]["quote_crossing"]=execution_report(quotes,val,decisions,rows[end].start_ns)
        folds.append(fold)
    return folds

def execution_forest_walk_forward(base, dynamic, cutoff, quotes, extra=()):
    """Fixed one-tick fee and one-packet delay; labels purged at each boundary."""
    from bisect import bisect_left
    from collections import Counter
    from futures_lab.research_forest import fit_forest
    seq=[q[0] for q in quotes]
    if any(y<=x for x,y in zip(seq,seq[1:])):
        raise ValueError("Nonmonotonic quotes")
    def label(s,boundary):
        i=bisect_left(seq,s.end_ns)
        j=bisect_left(seq,s.label_end_ns)
        if j>=len(seq) or i>=j or seq[i]>=s.label_end_ns-1 or seq[j]>=boundary:
            return None
        _,bid,ask=quotes[i]
        _,end_bid,end_ask=quotes[j]
        long_net=end_bid-ask-1
        short_net=bid-end_ask-1
        return SimpleNamespace(**{**vars(s),"target":int(long_net>0)-int(short_net>0)})
    folds=[]
    for k in range(4,8):
        start,end=cutoff*k//8,cutoff*(k+1)//8
        if start<21 or end-start<11: continue
        fold=dict(start=start,end=end-1)
        for name,rows in (("trade_only",base),("dynamic",dynamic),*extra):
            train=[v for s in rows[:start-1] if (v:=label(s,rows[start].start_ns)) is not None]
            val=[v for s in rows[start:end-1] if (v:=label(s,rows[end].start_ns)) is not None]
            result=dict(train_count=len(train),validation_count=len(val),train_classes=dict(Counter(s.target for s in train)),validation_classes=dict(Counter(s.target for s in val)),missing_train=start-1-len(train),missing_validation=end-start-1-len(val))
            if len(train)<20 or len(val)<10 or len({s.target for s in train})<2:
                result["skipped"]="insufficient labeled windows or classes"
            else:
                model=fit_forest(train)
                predictions=[model.predict(s.inputs) for s in val]
                result.update(correct=sum(p==s.target for p,s in zip(predictions,val)),accuracy=Fraction(sum(p==s.target for p,s in zip(predictions,val)),len(val)),predicted_classes=dict(Counter(predictions)),quote_crossing=execution_report(quotes,val,predictions,rows[end].start_ns))
            # Fixed research comparison: oversample only the training fold.
            # Validation retains its natural class distribution.
            if len(train)>=20 and len(val)>=10 and set(s.target for s in train)=={-1,0,1}:
                from random import Random
                rng=Random(42)
                classes={c:[s for s in train if s.target==c] for c in (-1,0,1)}
                count=min(1666,max(map(len,classes.values())))
                balanced=[s for c in (-1,0,1) for s in rng.choices(classes[c],k=count)]
                rng.shuffle(balanced)
                model=fit_forest(balanced,trees=25,max_depth=4)
                pred=[model.predict(s.inputs) for s in val]
                matrix={str(c):{str(d):sum(s.target==c and p==d for s,p in zip(val,pred)) for d in (-1,0,1)} for c in (-1,0,1)}
                recalls=[Fraction(matrix[str(c)][str(c)],sum(matrix[str(c)].values())) for c in (-1,0,1) if sum(matrix[str(c)].values())]
                signals=sum(p!=0 for p in pred)
                hits=sum(p!=0 and p==s.target for s,p in zip(val,pred))
                result["balanced_forest"]=dict(resampled_train_count=len(balanced),confusion_matrix=matrix,accuracy=Fraction(sum(p==s.target for s,p in zip(val,pred)),len(val)),neutral_baseline=Fraction(sum(s.target==0 for s in val),len(val)),macro_recall=sum(recalls)/len(recalls),directional_precision=Fraction(hits,signals) if signals else None,quote_crossing=execution_report(quotes,val,pred,rows[end].start_ns))
            else:
                result["balanced_forest"]=dict(skipped="requires all three training classes and sufficient windows")
            # Inner chronological selection; no outer validation or holdout tuning.
            if "balanced_forest" in result and "skipped" not in result["balanced_forest"]:
                split=start*3//4
                inner_train=[v for s in rows[:split-1] if (v:=label(s,rows[split].start_ns)) is not None]
                inner_val=[v for s in rows[split:start-1] if (v:=label(s,rows[start].start_ns)) is not None]
                policy=dict(selected="flat",inner_train_count=len(inner_train),inner_validation_count=len(inner_val),candidates=[])
                def gated(votes,threshold):
                    from futures_lab.research_forest import majority
                    direction=majority(votes)
                    return direction if direction and Fraction(votes.count(direction),len(votes))>=threshold else 0
                if len(inner_train)>=20 and len(inner_val)>=10 and set(s.target for s in inner_train)=={-1,0,1}:
                    rng=Random(42)
                    classes={c:[s for s in inner_train if s.target==c] for c in (-1,0,1)}
                    count=min(1666,max(map(len,classes.values())))
                    inner_balanced=[s for c in (-1,0,1) for s in rng.choices(classes[c],k=count)]
                    rng.shuffle(inner_balanced)
                    inner_model=fit_forest(inner_balanced,trees=25,max_depth=4)
                    votes=[inner_model.votes(s.inputs) for s in inner_val]
                    eligible=[]
                    for threshold in map(Fraction,("0.60","0.70","0.80","0.90")):
                        directions=[gated(v,threshold) for v in votes]
                        report=execution_report(quotes,inner_val,directions,rows[start].start_ns)
                        scenarios=[report[str(delay)] for delay in (1,5,20)]
                        worst=min(t["net_ticks_sensitivity"]["1"] for t in scenarios)
                        accepted=all(t["signals"]>=5 and t["scenarios"]==t["signals"] for t in scenarios) and worst>0
                        policy["candidates"].append(dict(threshold=str(threshold),eligible=accepted,worst_net_ticks=worst,quote_crossing=report))
                        if accepted: eligible.append((worst,threshold))
                    if eligible:
                        _,threshold=max(eligible)
                        policy["selected"]=str(threshold)
                        outer_pred=[gated(model.votes(s.inputs),threshold) for s in val]
                    else:
                        outer_pred=[0]*len(val)
                else:
                    policy["reason"]="insufficient inner windows or classes"
                    outer_pred=[0]*len(val)
                hits=sum(p!=0 and p==s.target for p,s in zip(outer_pred,val))
                signals=sum(p!=0 for p in outer_pred)
                policy.update(signals=signals,directional_hits=hits,directional_precision=Fraction(hits,signals) if signals else None,quote_crossing=execution_report(quotes,val,outer_pred,rows[end].start_ns))
                result["confidence_filtered_forest"]=policy
            fold[name]=result
        folds.append(fold)
    return folds

def dynamic_features(current):
    # Cumulative counters are sampled before each packet; differences exclude
    # updates in the final packet and never use a future packet.
    first,last=current[0]["prior_flow"],current[-1]["prior_flow"]
    def delta(side,key):
        value=last[side][key]-first[side][key]
        if type(value) is not int or value<0: raise ValueError("Invalid cumulative flow")
        return value
    def net(side):
        return sum(delta(side,k) for k in ("added","increased","repriced_in"))-sum(delta(side,k) for k in ("removed","decreased","repriced_out"))
    buy=sum(r["quantity"] for r in current if r["inferred_side"]=="buy")
    sell=sum(r["quantity"] for r in current if r["inferred_side"]=="sell")
    total=sum(r["quantity"] for r in current)
    return (Fraction(buy-sell,total),Fraction(buy+sell,total),net("buy"),net("sell"))

def samples(rows, size, augmented, neutral_ticks=0):
    # Keep packets indivisible; one observation per packet.
    groups=defaultdict(list)
    for row in rows:
        groups[row["sequence"]].append(row)
    seq=list(groups)
    if seq!=sorted(seq): raise ValueError("Nonmonotonic sequence")
    blocks=[seq[i:i+size] for i in range(0,len(seq)-size+1,size)]
    out=[]
    for a,b in zip(blocks,blocks[1:]):
        current=[r for s in a for r in groups[s]]
        future=[r for s in b for r in groups[s]]
        p=[r["price_ticks"] for r in current]
        q=[r["quantity"] for r in current]
        mean=lambda key:sum(Fraction(str(r[key])).limit_denominator(1000000) for r in current)/len(current)
        inputs=(p[-1]-p[0],max(p)-min(p),sum(q),len(q))
        inputs+= (mean("spread"),mean("imbalance"),mean("bid_quantity"),mean("ask_quantity")) if augmented else (0,0,0,0)
        if augmented=="dynamic": inputs=inputs[:4]+dynamic_features(current)
        if augmented=="ofi":
            first,last=current[0],current[-1]
            depth=mean("bid_quantity")+mean("ask_quantity")
            flows=[Fraction(last["prior_ofi"][i]-first["prior_ofi"][i],1)/depth for i in range(5)]
            coverage=Fraction(sum(last["prior_ofi_counts"][i]-first["prior_ofi_counts"][i] for i in range(5)),5*max(1,a[-1]-a[0]))
            inputs=(flows[0],sum(flows[1:]),coverage,mean("spread"),mean("imbalance"),mean("microprice_offset"),*dynamic_features(current)[:2])
        if augmented=="absorption": inputs=(mean("spread"),mean("imbalance"),mean("microprice_offset"),dynamic_features(current)[0],*absorption_features(current))
        if augmented in ("liquidity","liquidity_volume"):
            # Matched eight-dimensional ablation: identical wall and context features.
            inputs=(mean("spread"),dynamic_features(current)[0],*current[-1]["liquidity_features"],*(current[-1]["liquidity_executed_volume"] if augmented=="liquidity_volume" else (0,0)))
        if augmented=="fusion":
            # Eight-dimensional causal fusion; wall features are the prepacket snapshot.
            first,last=current[0],current[-1]
            depth=mean("bid_quantity")+mean("ask_quantity")
            if depth<=0: raise ValueError("Invalid mean depth")
            flows=[Fraction(last["prior_ofi"][i]-first["prior_ofi"][i],1)/depth for i in range(5)]
            packet_delta=defaultdict(int)
            for row in current:
                sign={"buy":1,"sell":-1}.get(row["inferred_side"],0)
                packet_delta[row["sequence"]]+=sign*row["quantity"]
            persistence=Fraction(sum((v>0)-(v<0) for v in packet_delta.values()),len(packet_delta))
            buy_abs,sell_abs,ask_replen,bid_replen=absorption_features(current)
            absorption_pressure=(buy_abs-sell_abs)+(ask_replen-bid_replen)
            inputs=(flows[0],sum(flows[1:]),persistence,absorption_pressure,*last["liquidity_features"])
        if augmented=="hybrid": inputs=inputs[:2]+(mean("spread"),mean("imbalance"))+dynamic_features(current)
        if not all(math.isfinite(v) for v in inputs): raise ValueError("Nonfinite features")
        delta=future[-1]["price_ticks"]-p[-1]
        out.append(SimpleNamespace(symbol=current[0]["symbol"],start_ns=a[0],end_ns=a[-1]+1,label_end_ns=b[-1]+1,inputs=inputs,future_delta_ticks=delta,target=(delta>neutral_ticks)-(delta< -neutral_ticks)))
    return out

def main():
    root=Path("b3-data")
    rows=json.loads((root/"pretrade-candidates.json").read_text())
    grouped=defaultdict(list)
    for r in rows:
        if r["quote_scope"]!="previous_packet" or r["aggressor_verified"] is not False: raise ValueError("Unexpected schema")
        grouped[r["symbol"]].append(r)
    results={}
    for symbol,items in grouped.items():
        for size in (20,50):
            key=f"{symbol}/{size}"
            base=samples(items,size,False)
            book=samples(items,size,True)
            n=len(base)
            a,b=int(n*.6),int(n*.8)
            if a<20 or b-a<10 or n-b<10:
                results[key]={"skipped":"insufficient windows","windows":n}
                continue
            results[key]={"trade_only":benchmark(base[:a-1],base[a:b-1]),"with_book":benchmark(book[:a-1],book[a:b-1]),"holdout_count":n-b,"walk_forward":walk_forward(base,book,b)}
            if all("prior_flow" in row and "inferred_side" in row for row in items):
                dynamic=samples(items,size,"dynamic")
                results[key]["dynamic_flow"]=benchmark(dynamic[:a-1],dynamic[a:b-1])
                results[key]["dynamic_walk_forward"]=walk_forward(base,dynamic,b)
                hybrid=samples(items,size,"hybrid")
                results[key]["hybrid_flow"]=benchmark(hybrid[:a-1],hybrid[a:b-1])
                results[key]["hybrid_walk_forward"]=walk_forward(base,hybrid,b)
                # Fixed cost-aware target: moves <= one tick cannot cover assumed cost.
                cost_base=samples(items,size,False,neutral_ticks=1)
                cost_dynamic=samples(items,size,"dynamic",neutral_ticks=1)
                quotes_by_sequence={}
                for row in items:
                    if "bid_ticks" not in row or "ask_ticks" not in row: continue
                    q=(row["sequence"],row["bid_ticks"],row["ask_ticks"])
                    if q[0] in quotes_by_sequence and quotes_by_sequence[q[0]]!=q:
                        raise ValueError("Conflicting prepacket quote")
                    quotes_by_sequence[q[0]]=q
                quotes=sorted(q for q in quotes_by_sequence.values() if 0<q[1]<q[2])
                results[key]["cost_target_walk_forward"]=walk_forward(cost_base,cost_dynamic,b,quotes=quotes)
                extra=[]
                if all(all(k in row for k in ("prior_ofi","prior_ofi_counts","liquidity_features")) for row in items):
                    fusion=samples(items,size,"fusion",neutral_ticks=1)
                    extra.append(("fusion",fusion))
                else:
                    results[key]["fusion_skipped"]="missing OFI or liquidity fields"
                results[key]["execution_target_forest"]=execution_forest_walk_forward(cost_base,cost_dynamic,b,quotes,extra=extra)
                results[key]["quote_execution_scope"]="sparse trade-bearing prepacket quotes; packet delay not time; independent hypothetical signals, not portfolio PnL"
                absorption=samples(items,size,"absorption",neutral_ticks=1)
                results[key]["absorption_cost_walk_forward"]=walk_forward(cost_dynamic,absorption,b)
                if all("liquidity_features" in row for row in items):
                    liquidity=samples(items,size,"liquidity",neutral_ticks=1)
                    results[key]["liquidity_cost_walk_forward"]=walk_forward(cost_dynamic,liquidity,b)
                    if all("liquidity_executed_volume" in row for row in items):
                        volume=samples(items,size,"liquidity_volume",neutral_ticks=1)
                        results[key]["liquidity_volume_ablation"]=walk_forward(liquidity,volume,b)
                if all("prior_ofi" in row and "prior_ofi_counts" in row for row in items):
                    ofi=samples(items,size,"ofi",neutral_ticks=1)
                    results[key]["ofi_cost_walk_forward"]=walk_forward(cost_dynamic,ofi,b)
    report=dict(results=results,experimental=True,training_approved=False,live_approved=False,final_test_used=False,wire_sequence_verified=False)
    output=json.dumps(report,default=float,indent=2)
    (root/"book-training.json").write_text(output)
    # Compact log first, full report retained in artifact even if log transport truncates.
    summary={}
    for key,value in results.items():
        folds=value.get("execution_target_forest",[])
        summary[key]={name:[dict(selected=fold[name].get("confidence_filtered_forest",{}).get("selected"),signals=fold[name].get("confidence_filtered_forest",{}).get("signals"),net=fold[name].get("confidence_filtered_forest",{}).get("quote_crossing",{}).get("1",{}).get("net_ticks_sensitivity",{}).get("1"),balanced=fold[name].get("balanced_forest",{}).get("quote_crossing",{}).get("1"),candidates=[dict(threshold=c["threshold"],eligible=c["eligible"],worst_net_ticks=c["worst_net_ticks"]) for c in fold[name].get("confidence_filtered_forest",{}).get("candidates",[])]) for fold in folds if name in fold] for name in ("trade_only","dynamic","fusion")}
    print("FOREST_SUMMARY "+json.dumps(summary,default=float,separators=(",",":")))
    print(output)
if __name__=="__main__": main()
