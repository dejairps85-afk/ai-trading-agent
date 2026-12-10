"""Research-only possible absorption: opposing executed flow with a persistent displayed level and limited adverse price movement. Not proof of order replenishment or trader intent.

A level is not an individual order or executed trade. Sending timestamps are
not receive or order execution timestamps. Never use a future row for a signal.
"""
from bisect import bisect_left


def evaluate(rows, *, threshold=250, persistence_ms=50, horizon_ms=1000,
             latency_ms=10, max_distance_ticks=5, max_spread_ticks=2, flow_min=50, max_adverse_ticks=1):
    params=(threshold,persistence_ms,horizon_ms,latency_ms,max_distance_ticks,max_spread_ticks)
    if any(type(x) is not int or x<=0 for x in params):
        raise ValueError("Invalid settings")
    if type(flow_min) is not int or flow_min<=0 or type(max_adverse_ticks) is not int or max_adverse_ticks<0:raise ValueError('Invalid absorption settings')
    persistence=persistence_ms*1000000
    horizon=horizon_ms*1000000
    latency=latency_ms*1000000
    runs=[]
    run=[]
    previous=None
    seen=set()
    for row in rows:
        p,t=row["packet"],row["sending_ns"]
        if type(p) is not int or type(t) is not int or t<=0 or p in seen:
            raise ValueError("Invalid packet or time")
        seen.add(p)
        interval=(row["interval_start"],row["interval_end"])
        if previous is not None and (p<=previous[0] or t<previous[1]):
            raise ValueError("Packet or timestamp regression")
        b,a=row["bid_ticks"],row["ask_ticks"]
        valid=(row.get("endpoint_reconciled") is True and row.get("security_status")=="OPEN"
               and type(b) is int and type(a) is int and 0<b<a)
        if not valid or (previous is not None and (p!=previous[0]+1 or interval!=previous[2])):
            if run:runs.append(run)
            run=[]
        if valid:run.append(row)
        previous=(p,t,interval)
    if run:runs.append(run)
    output=[]
    for run in runs:
        times=[r["sending_ns"] for r in run]
        tracked=None
        since=None
        buy=sell=unknown=0
        start_mid2=0
        adverse2=0
        i=0
        while i<len(run):
            r=run[i]
            b,a=r["bid_ticks"],r["ask_ticks"]
            def nearest(levels,best,side):
                for price,qty in levels:
                    distance=side*(best-price)
                    if type(price) is not int or type(qty) is not int or qty<=0 or distance<0:
                        raise ValueError("Invalid book level")
                    if distance<=max_distance_ticks and qty>=threshold:
                        return price
                return None
            bid=nearest(r["bid_levels_5"],b,1)
            ask=nearest(r["ask_levels_5"],a,-1)
            key=(1,bid) if bid is not None and ask is None else (-1,ask) if ask is not None and bid is None else None
            if a-b>max_spread_ticks:key=None
            if key!=tracked:
                tracked=key
                since=times[i]
                buy=sell=unknown=0
                start_mid2=b+a
                adverse2=0
            if key is not None:
                adverse2=max(adverse2,-key[0]*(b+a-start_mid2))
                if adverse2>2*max_adverse_ticks:
                    tracked=None
                    since=None
                    buy=sell=unknown=0
                    i+=1
                    continue
            if flow_min and key is not None:
                q=(r['summary_buy'],r['summary_sell'],r['summary_unknown'])
                if any(type(v) is not int or v<0 for v in q):raise ValueError('Invalid aggression counts')
                buy+=q[0];sell+=q[1];unknown+=q[2]
            if key is None or times[i]-since<persistence:
                i+=1
                continue
            if -key[0]*(buy-sell)-unknown<flow_min:
                i+=1
                continue
            entry=bisect_left(times,times[i]+latency,i+1)
            if entry==len(run):break
            exit_idx=bisect_left(times,times[entry]+horizon,entry+1)
            if exit_idx==len(run):break
            first,last=run[entry],run[exit_idx]
            if first['ask_ticks']-first['bid_ticks']>max_spread_ticks:
                tracked=None
                since=None
                buy=sell=unknown=0
                i=entry+1
                continue
            side=key[0]
            gross=(last["bid_ticks"]-first["ask_ticks"] if side==1 else first["bid_ticks"]-last["ask_ticks"])
            output.append(dict(signal_packet=r["packet"],signal_ns=times[i],entry_packet=first["packet"],exit_packet=last["packet"],side=side,level_ticks=key[1],threshold=threshold,flow_min=flow_min,observed_summary_buy=buy,observed_summary_sell=sell,observed_summary_unknown=unknown,max_adverse_twice_ticks=adverse2,possible_absorption=True,replenishment_verified=False,persistence_ms=persistence_ms,horizon_ms=horizon_ms,latency_ms=latency_ms,actual_holding_ns=times[exit_idx]-times[entry],gross_quote_ticks=gross,net_quote_brl=gross-1,net_quote_brl_one_tick_slippage=gross-3,target_50_points=gross>=10,training_approved=False,live_approved=False,executable_pnl=False))
            # Start a fresh observation after exit, no overlap or reused persistence.
            tracked=None
            since=None
            buy=sell=unknown=0
            i=exit_idx+1
    return output
