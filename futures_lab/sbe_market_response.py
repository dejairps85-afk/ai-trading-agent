"""Descriptive conditional market-response frequencies, not an online model.

Fixed, disjoint observation/outcome windows; all labels are assigned only
after the observation and assumed entry latency. No causal attribution.
"""
from bisect import bisect_left
from collections import Counter,defaultdict
from math import sqrt

def observations(rows, *, observation_ms=100, horizon_ms=500, latency_ms=10,
                 flow_min=50, large_level=250):
    if any(type(v) is not int or v<=0 for v in (observation_ms,horizon_ms,latency_ms,flow_min,large_level)):
        raise ValueError("Invalid study parameters")
    runs=[]
    run=[]
    prev=None
    for r in rows:
        p,t=r["packet"],r["sending_ns"]
        if type(p) is not int or type(t) is not int or t<=0 or (prev and (p<=prev[0] or t<prev[1])):
            raise ValueError("Invalid chronology")
        interval=(r["interval_start"],r["interval_end"])
        bid,ask=r["bid_ticks"],r["ask_ticks"]
        valid=r.get("endpoint_reconciled") is True and r.get("security_status")=="OPEN" and type(bid) is int and type(ask) is int and 0<bid<ask
        if not valid or (prev and (p!=prev[0]+1 or interval!=prev[2])):
            if run:runs.append(run)
            run=[]
        if valid:run.append(r)
        prev=(p,t,interval)
    if run:runs.append(run)
    out=[]
    for run in runs:
        times=[r["sending_ns"] for r in run]
        i=0
        while i<len(run):
            # First row at or after cutoff is not part of the observation.
            cutoff=bisect_left(times,times[i]+observation_ms*1000000,i+1)
            if cutoff==len(run):break
            signal=cutoff-1
            entry=bisect_left(times,times[signal]+latency_ms*1000000,cutoff)
            if entry==len(run):break
            exit_idx=bisect_left(times,times[entry]+horizon_ms*1000000,entry+1)
            if exit_idx==len(run):break
            start,end,first,last=(run[j] for j in (i,signal,entry,exit_idx))
            buy=sell=unknown=0
            for row in run[i:cutoff]:
                q=(row["summary_buy"],row["summary_sell"],row["summary_unknown"])
                if any(type(v) is not int or v<0 for v in q):raise ValueError("Invalid aggression quantity")
                buy+=q[0];sell+=q[1];unknown+=q[2]
            delta=buy-sell
            flow=1 if delta-unknown>=flow_min else -1 if -delta-unknown>=flow_min else 0
            mid=lambda r:r["bid_ticks"]+r["ask_ticks"]
            move=mid(end)-mid(start)
            response=1 if move>=2 else -1 if move<=-2 else 0
            def large(levels):
                if any(type(p) is not int or type(q) is not int or q<=0 for p,q in levels):raise ValueError("Invalid level")
                return any(q>=large_level for _,q in levels)
            bid,ask=large(end["bid_levels_5"]),large(end["ask_levels_5"])
            depth="both" if bid and ask else "bid" if bid else "ask" if ask else "neither"
            pattern="weak_flow" if flow==0 else "followed_flow" if response==flow else "opposed_flow" if response==-flow else "stalled_flow"
            future=mid(last)-mid(first)
            up=last["bid_ticks"]-first["ask_ticks"]-1
            down=first["bid_ticks"]-last["ask_ticks"]-1
            out.append(dict(start_packet=start["packet"],signal_packet=end["packet"],entry_packet=first["packet"],exit_packet=last["packet"],flow=flow,response=response,depth=depth,pattern=pattern,delta=delta,unknown=unknown,future="up" if future>=2 else "down" if future<=-2 else "flat",buy_net_brl=up,sell_net_brl=down,buy_stress_net_brl=up-2,sell_stress_net_brl=down-2,training_approved=False,live_approved=False))
            i=exit_idx+1
    return out

def _wilson(k,n):
    if not n:return None
    z=1.95996398454
    p=k/n
    center=(p+z*z/(2*n))/(1+z*z/n)
    margin=z*sqrt(p*(1-p)/n+z*z/(4*n*n))/(1+z*z/n)
    return [max(0,center-margin),min(1,center+margin)]

def summarize(rows):
    groups=defaultdict(list)
    for r in rows:
        groups[("all",)].append(r)
        groups[(r["pattern"],r["flow"],r["depth"])].append(r)
    result=[]
    for key,rs in sorted(groups.items(),key=lambda x:str(x[0])):
        n=len(rs)
        counts=Counter(r["future"] for r in rs)
        result.append(dict(pattern=list(key),n=n,counts={k:counts[k] for k in ("up","down","flat")},frequencies={k:counts[k]/n for k in ("up","down","flat")},wilson95_descriptive={k:_wilson(counts[k],n) for k in ("up","down","flat")},buy_positive=sum(r["buy_net_brl"]>0 for r in rs),sell_positive=sum(r["sell_net_brl"]>0 for r in rs),buy_mean_net_brl=sum(r["buy_net_brl"] for r in rs)/n,sell_mean_net_brl=sum(r["sell_net_brl"] for r in rs)/n,buy_stress_mean_net_brl=sum(r["buy_stress_net_brl"] for r in rs)/n,sell_stress_mean_net_brl=sum(r["sell_stress_net_brl"] for r in rs)/n,small_sample=n<30,independent_sessions_verified=False,training_approved=False,live_approved=False))
    return result
