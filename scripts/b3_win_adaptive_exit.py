"""Matched offline comparison of entry-independent exits; no live approval."""
import json
from bisect import bisect_left
from collections import Counter, defaultdict
from fractions import Fraction
from pathlib import Path
from types import SimpleNamespace
from scripts.b3_win_deep_barrier_training import QuotePath, fit_balanced, gate, THRESHOLDS, DELAYS, FEE
from scripts.b3_book_training import samples

LOOKBACK=50
ENTRY_HORIZON=200
MAX_HORIZON=2000
FLOW_BLOCK=20
PROTECTION=10
ARMS=("fixed_50_25","fixed_70_35","fixed_100_50","volatility","flow_exit")
BARRIERS={"fixed_50_25":(10,5),"fixed_70_35":(14,7),"fixed_100_50":(20,10)}

class Market:
    def __init__(self,items):
        grouped=defaultdict(list)
        for r in items:
            if r["quote_scope"]!="previous_packet" or r["aggressor_verified"] is not False:
                raise ValueError("Unexpected quote schema")
            grouped[r["sequence"]].append(r)
        seq=list(grouped)
        if seq!=sorted(seq): raise ValueError("Nonmonotonic packets")
        quotes=[]
        self.flow={}
        self.ranges=[]
        for i,(s,rows) in enumerate(grouped.items()):
            q={(r["bid_ticks"],r["ask_ticks"]) for r in rows}
            if len(q)!=1: raise ValueError("Conflicting quote")
            b,a=next(iter(q))
            quotes.append((s,b,a))
            self.ranges.append((min(r["price_ticks"] for r in rows),max(r["price_ticks"] for r in rows)))
            # Disjoint completed blocks, no observation from a later packet.
            if (i+1)%FLOW_BLOCK==0:
                block=seq[i-FLOW_BLOCK+1:i+1]
                trades=[r for x in block for r in grouped[x]]
                buy=sum(r["quantity"] for r in trades if r["inferred_side"]=="buy")
                sell=sum(r["quantity"] for r in trades if r["inferred_side"]=="sell")
                total=sum(r["quantity"] for r in trades)
                first,last=trades[0],trades[-1]
                ofi=sum(y-x for x,y in zip(first["prior_ofi"],last["prior_ofi"]))
                # Quote-inferred pressure is a proxy, not actual aggressor identity.
                direction=((buy>sell)-(buy<sell)) if 2*(buy+sell)>=total else None
                book_direction=(ofi>0)-(ofi<0)
                self.flow[i]=(i-FLOW_BLOCK+1,direction,book_direction)
        self.path=QuotePath(quotes)
        self.seq=self.path.seq

    def bounds(self,s,delay,horizon,boundary):
        i=bisect_left(self.seq,s.end_ns-1+delay)
        end=bisect_left(self.seq,s.end_ns)+horizon-1
        if end>=len(self.seq): return None
        j=bisect_left(self.seq,self.seq[end]+delay)
        if j>=len(self.seq) or i>=end or j>=boundary: return None
        return i,j

    def markout(self,s,d,delay,boundary):
        bounds=self.bounds(s,delay,ENTRY_HORIZON,boundary)
        if bounds is None: return None
        i,j=bounds
        _,b,a=self.path.quotes[i]
        _,eb,ea=self.path.quotes[j]
        return ("markout",eb-a-FEE if d==1 else b-ea-FEE,j)

    def outcome(self,s,d,delay,boundary,arm):
        bounds=self.bounds(s,delay,MAX_HORIZON,boundary)
        if bounds is None: return None
        i,j=bounds
        _,b,a=self.path.quotes[i]
        entry=a if d==1 else b
        if arm in BARRIERS:
            gain,stop=BARRIERS[arm]
        elif arm=="volatility":
            lo=bisect_left(self.seq,s.start_ns)
            hi=bisect_left(self.seq,s.end_ns)
            span=max(x[1] for x in self.ranges[lo:hi])-min(x[0] for x in self.ranges[lo:hi])
            stop=max(5,min(PROTECTION,(span+1)//2))
            gain=2*stop
        elif arm=="flow_exit":
            gain,stop=None,PROTECTION
        else: raise ValueError("Unknown exit")
        weak=0
        pending=None
        for k in range(i,j+1):
            _,b,a=self.path.quotes[k]
            gross=b-entry if d==1 else entry-a
            if gross<=-stop: return ("stop",gross-FEE,k)
            if gain is not None and gross>=gain: return ("gain",gain-FEE,k)
            if pending is not None and k>=pending: return ("flow",gross-FEE,k)
            # A block ending at k is known only after the completed packet.
            # Exit at a later observed quote, never this packet's pretrade quote.
            if arm=="flow_exit" and pending is None and k in self.flow:
                start,trade,ofi=self.flow[k]
                if start>i:
                    weak=weak+1 if trade is not None and d*trade<=0 and d*ofi<=0 else 0
                    if weak>=2:
                        pending=bisect_left(self.seq,self.seq[k]+delay)
        return ("timeout",gross-FEE,j)

def report(rows,pred,outcome):
    result={}
    for delay in DELAYS:
        lock=-1
        trades=[]
        for s,d in zip(rows,pred):
            if not d or s.end_ns-1<=lock: continue
            t=outcome(s,d,delay)
            if t is None: raise ValueError("Unpurged outcome")
            trades.append(t)
            lock=s.market.seq[t[2]]
        c=Counter(x[0] for x in trades)
        pnl=[x[1] for x in trades]
        equity=peak=drawdown=0
        for v in pnl:
            equity+=v
            peak=max(peak,equity)
            drawdown=max(drawdown,peak-equity)
        result[str(delay)]=dict(signals=len(pnl),positive=sum(v>0 for v in pnl),net_ticks=sum(pnl),
            gain=c["gain"],stop=c["stop"],flow=c["flow"],timeout=c["timeout"],
            markout=c["markout"],gross_profit_ticks=sum(v for v in pnl if v>0),
            gross_loss_ticks=-sum(v for v in pnl if v<0),max_drawdown_ticks=drawdown)
    return result

def experiment(market,rows):
    def partition(lo,hi,boundary):
        out=[]
        for s in rows[lo:hi]:
            # Identical eligible entries and full maximum horizon purge across exit arms.
            if any(market.bounds(s,d,MAX_HORIZON,boundary) is None for d in DELAYS): continue
            marks={(d,delay):market.markout(s,d,delay,boundary) for d in (-1,1) for delay in DELAYS}
            if any(t is None for t in marks.values()): continue
            winners=[d for d in (-1,1) if marks[d,1][1]>0]
            out.append(SimpleNamespace(**{**vars(s),"target":winners[0] if len(winners)==1 else 0,
                "market":market,"marks":marks,"boundary":boundary}))
        return out
    results=[]
    for k in (2,3):
        start,end=len(rows)*k//4,len(rows)*(k+1)//4
        split=start*2//3
        if start<30 or end-start<12: continue
        boundary=lambda i: bisect_left(market.seq,rows[i].start_ns) if i<len(rows) else len(market.seq)
        inner_train=partition(0,split,boundary(split))
        inner_val=partition(split,start,boundary(start))
        train=partition(0,start,boundary(start))
        val=partition(start,end,boundary(end))
        item=dict(train=len(train),validation=len(val),inner_train=len(inner_train),inner_validation=len(inner_val),
                  train_classes=dict(Counter(s.target for s in train)),selected="flat",candidates=[])
        inner,model=fit_balanced(inner_train),fit_balanced(train)
        if inner is None or model is None or len(inner_val)<10 or len(val)<10:
            item["reason"]="insufficient classes or validation"
            results.append(item); continue
        votes=[inner.votes(s.inputs) for s in inner_val]
        eligible=[]
        for threshold in THRESHOLDS:
            q=report(inner_val,[gate(v,threshold) for v in votes],lambda s,d,delay:s.marks[d,delay])
            worst=min(v["net_ticks"] for v in q.values())
            ok=worst>0 and all(v["signals"]>=5 for v in q.values())
            item["candidates"].append(dict(threshold=str(threshold),eligible=ok,markout=q))
            if ok: eligible.append((worst,threshold))
        outer_votes=[model.votes(s.inputs) for s in val]
        raw=[model.predict(s.inputs) for s in val]
        gated=[0]*len(val)
        if eligible:
            threshold=max(eligible)[1]
            item["selected"]=str(threshold)
            gated=[gate(v,threshold) for v in outer_votes]
        item["arms"]={}
        for arm in (*ARMS,"short_markout"):
            def outcome(s,d,delay):
                return s.marks[d,delay] if arm=="short_markout" else market.outcome(s,d,delay,s.boundary,arm)
            item["arms"][arm]=dict(ungated=report(val,raw,outcome),filtered=report(val,gated,outcome))
        results.append(item)
    return results

def self_test():
    # Verify protection, exact fixed gain, and delayed flow exit on synthetic quotes.
    m=Market.__new__(Market)
    m.path=QuotePath([(i,100,101) for i in range(1,2105)])
    m.seq=m.path.seq
    m.ranges=[(100,101)]*len(m.seq)
    m.flow={39:(20,-1,-1),59:(40,-1,-1)}
    s=SimpleNamespace(start_ns=1,end_ns=11,market=m)
    assert m.outcome(s,1,1,len(m.seq),"flow_exit")==("flow",-3,60)
    assert m.outcome(s,1,5,len(m.seq),"flow_exit")==("flow",-3,64)
    q=list(m.path.quotes);q[25]=(26,90,91)
    m.path=QuotePath(q)
    assert m.outcome(s,1,1,len(m.seq),"flow_exit")==("stop",-13,25)
    q[25]=(26,111,112);m.path=QuotePath(q)
    assert m.outcome(s,1,1,len(m.seq),"fixed_50_25")==("gain",8,25)
    assert m.outcome(s,1,1,50,"flow_exit") is None

def main():
    self_test()
    root=Path("b3-data")
    provenance=json.loads((root/"candidate-replay.json").read_text())
    if provenance.get("reference_run")!=47200363670 or provenance.get("overlap_sequence_count")!=0:
        raise ValueError("Unexpected replay provenance")
    items=[r for r in json.loads((root/"pretrade-candidates.json").read_text()) if r["symbol"]=="WINJ25"]
    seq=sorted({r["sequence"] for r in items})
    # Preserve at least last 25% of sequences, including all earlier final holdouts.
    cutoff=seq[len(seq)*3//4]
    items=[r for r in items if r["sequence"]<cutoff]
    market=Market(items)
    result=dict(source_run=47210881947,contract="WINJ25",pretrade_rows=len(items),
        unique_sequences=len(market.seq),cutoff_exclusive=cutoff,entry_lookback=LOOKBACK,
        entry_horizon=ENTRY_HORIZON,max_horizon=MAX_HORIZON,fee_ticks=FEE,
        flow_block=FLOW_BLOCK,protection_ticks=PROTECTION,training_approved=False,
        live_approved=False,final_test_used=False,independent_session=False,
        caveat="Same capture reused for exploratory development. Sparse quotes and inferred aggression; no verified fills. Entry predictions shared, actual trade counts differ by position occupancy.",
        results={})
    for mode in ("dynamic","fusion"):
        rows=samples(items,LOOKBACK,mode)
        result["results"][mode]=experiment(market,rows)
        print("ADAPTIVE_RESULT "+json.dumps(dict(mode=mode,folds=result["results"][mode]),separators=(",",":")))
    print("ADAPTIVE_SOURCE "+json.dumps({k:v for k,v in result.items() if k!="results"},separators=(",",":")))
    (root/"win-adaptive-exit-report.json").write_text(json.dumps(result,indent=2))

if __name__=="__main__": main()
