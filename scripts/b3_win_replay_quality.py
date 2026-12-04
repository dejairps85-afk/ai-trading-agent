"""Audit existing candidate replay artifacts, without fitting or opening outcome holdouts."""
import json
from collections import Counter
from pathlib import Path
from math import isfinite

SOURCES=(("first",200000,47016558306),("extension",500000,47200363670),("deep",2000000,47210881947))
KEYS=("added","removed","increased","decreased","repriced_out","repriced_in")
FILES=("snapshot.zip","incremental.zip","templates.zip")

def quantiles(counter):
    n=sum(counter.values())
    if not n: return {}
    out={"count":n,"max":max(counter)}
    for p in (50,90,99):
        rank=(n*p+99)//100
        seen=0
        for value,count in sorted(counter.items()):
            seen+=count
            if seen>=rank:
                out["p"+str(p)]=value
                break
    return out

def category(p,b,a):
    if p<b: return "below_bid"
    if p==b: return "at_bid"
    if p<a: return "inside"
    if p==a: return "at_ask"
    return "above_ask"

def flow_vector(r):
    return tuple(r["prior_flow"][side][key] for side in ("buy","sell") for key in KEYS)

def audit(rows):
    counters=Counter()
    volume=Counter()
    errors=Counter()
    spreads=Counter()
    gaps=Counter()
    prev=None
    for r in rows:
        s,p,b,a,q=(r[k] for k in ("sequence","price_ticks","bid_ticks","ask_ticks","quantity"))
        if not all(type(v) is int for v in (s,p,b,a,q)) or not (0<b<a and p>0 and q>0):
            errors["invalid_quote_trade"]+=1
            continue
        cat=category(p,b,a)
        counters[cat]+=1
        volume[cat]+=q
        expected={"at_bid":"sell","at_ask":"buy"}.get(cat,"unknown")
        if r["inferred_side"]!=expected: errors["inference_rule_mismatch"]+=1
        if r["quote_scope"]!="previous_packet" or r["aggressor_verified"] is not False:
            errors["unexpected_provenance_flag"]+=1
        if r["spread"]!=a-b: errors["spread_mismatch"]+=1
        bv,av=r["bid_quantity"],r["ask_quantity"]
        if not (type(bv) is int and type(av) is int and min(bv,av)>0):
            errors["invalid_depth"]+=1
        elif not isfinite(r["imbalance"]) or abs(r["imbalance"]-(bv-av)/(bv+av))>1e-9:
            errors["imbalance_mismatch"]+=1
        micro=p+r["microprice_offset"]
        if not isfinite(micro) or not b-1e-7<=micro<=a+1e-7:
            errors["microprice_outside_quote"]+=1
        flow=flow_vector(r)
        ofi=tuple(r["prior_ofi"])
        counts=tuple(r["prior_ofi_counts"])
        if len(ofi)!=5 or len(counts)!=5 or any(type(v) is not int for v in ofi+counts+flow) or any(v<0 for v in counts+flow):
            errors["invalid_counter_schema"]+=1
        state=(b,a,bv,av,flow,ofi,counts)
        if prev is None or s!=prev[0]:
            spreads[a-b]+=1
            if prev is not None:
                gaps[s-prev[0]]+=1
                if s<=prev[0]: errors["sequence_regression"]+=1
                if any(x<y for x,y in zip(flow,prev[1][4])): errors["flow_regression"]+=1
                if any(x<y for x,y in zip(counts,prev[1][6])): errors["ofi_count_regression"]+=1
                if any(x-y>max(0,s-prev[0]) for x,y in zip(counts,prev[1][6])): errors["ofi_count_exceeds_packet_gap"]+=1
        elif state!=prev[1]:
            errors["inconsistent_prepacket_state"]+=1
        prev=(s,state)
    return dict(rows=len(rows),trade_location=dict(counters),volume_location=dict(volume),
                inferred_trade_rows=counters["at_bid"]+counters["at_ask"],
                total_volume=sum(volume.values()),inferred_volume=volume["at_bid"]+volume["at_ask"],
                quote_spread_ticks=quantiles(spreads),trade_packet_gap=quantiles(gaps),
                missing_intermediate_quote_slots=sum(max(0,g-1)*n for g,n in gaps.items()),
                errors=dict(errors))

def self_test():
    assert [category(p,10,12) for p in (9,10,11,12,13)]==["below_bid","at_bid","inside","at_ask","above_ask"]
    assert quantiles(Counter({1:9,5:1}))=={"count":10,"max":5,"p50":1,"p90":1,"p99":5}
    r=dict(sequence=10,price_ticks=12,bid_ticks=10,ask_ticks=12,quantity=2,
           inferred_side="buy",quote_scope="previous_packet",aggressor_verified=False,
           spread=2,bid_quantity=10,ask_quantity=10,imbalance=0.,microprice_offset=-1.,
           prior_flow={side:{key:0 for key in KEYS} for side in ("buy","sell")},
           prior_ofi=[0]*5,prior_ofi_counts=[0]*5)
    result=audit([r,dict(r,sequence=13)])
    assert result["errors"]=={} and result["missing_intermediate_quote_slots"]==2
    assert audit([dict(r,inferred_side="sell")])["errors"]["inference_rule_mismatch"]==1

def main():
    self_test()
    result={"sources":[],"same_capture":True,"training_approved":False,"live_approved":False,
            "final_test_used":False,"scope":"Market diagnostics limited to first half of unique sequences per segment; full structural identity and metadata checks only. No outcomes or fitting."}
    hashes=None
    seen=set()
    last=None
    snapshot=None
    for label,cap,run in SOURCES:
        root=Path(label)
        meta=json.loads((root/"candidate-replay.json").read_text())
        win=meta["results"]["WINJ25"]
        if meta["max_packets_per_contract"]!=cap or win["counts"]["packets"]!=cap or not win["book_valid"] or win["error"] is not None:
            raise ValueError("Unexpected replay report "+label)
        h={name:json.loads((root/(name+".integrity.json")).read_text())["sha256"] for name in FILES}
        boundary=(win["boundary"],win["chronology"]["snapshot_sending_time"])
        if hashes is not None and (h!=hashes or boundary!=snapshot):
            raise ValueError("Source mismatch")
        hashes,snapshot=h,boundary
        items=[r for r in json.loads((root/"pretrade-candidates.json").read_text()) if r["symbol"]=="WINJ25"]
        seq=[r["sequence"] for r in items]
        ids={r["trade_id"] for r in items}
        if not items or len(items)!=win["counts"]["pretrade_rows"] or len(ids)!=len(items) or ids&seen or seq!=sorted(seq) or (last is not None and seq[0]<=last):
            raise ValueError("Identity or ordering mismatch "+label)
        seen.update(ids)
        last=seq[-1]
        unique=sorted(set(seq))
        midpoint=unique[len(unique)//2]
        summary=audit([r for r in items if r["sequence"]<midpoint])
        summary.update(label=label,run=run,all_rows=len(items),all_unique_sequences=len(unique),
                       first_sequence=seq[0],last_sequence=last,diagnostic_cutoff_exclusive=midpoint,
                       chronology=win["chronology"])
        result["sources"].append(summary)
        print("WIN_QUALITY "+json.dumps(summary,separators=(",",":")))
    result["hashes"]=hashes
    result["contract"]="WINJ25"
    result["chronology_warning"]="Contract label J25 and capture SendingTime 20261015 are inconsistent with ordinary live contract chronology; exchange session and feed equivalence remain unverified."
    Path("win-replay-quality.json").write_text(json.dumps(result,indent=2))

if __name__=="__main__": main()
