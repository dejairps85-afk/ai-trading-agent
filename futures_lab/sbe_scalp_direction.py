"""Research-only scalping benchmark with causal level/flow signals and quote-triggered exits.

A level is not an individual order or executed trade. Sending timestamps are
not receive or order execution timestamps. Never use a future row for a signal.
"""
from bisect import bisect_left


def evaluate(rows, *, threshold=250, persistence_ms=50, horizon_ms=1000,
             latency_ms=10, max_distance_ticks=5, max_spread_ticks=2, flow_min=0,
             target_brl=4, stop_brl=3, target_basis='net', slippage_ticks_per_side=0, direction=1):
    if type(direction) is not int or direction not in (-1,1):raise ValueError('Invalid direction')
    params=(threshold,persistence_ms,horizon_ms,latency_ms,max_distance_ticks,max_spread_ticks)
    if any(type(x) is not int or x<=0 for x in params):
        raise ValueError("Invalid settings")
    if type(flow_min) is not int or flow_min<0:raise ValueError('Invalid flow threshold')
    if type(target_brl) is not int or target_brl<=0 or type(stop_brl) is not int or stop_brl<=0 or target_basis not in ('gross','net') or type(slippage_ticks_per_side) is not int or slippage_ticks_per_side<0:
        raise ValueError('Invalid exit settings')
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
            if flow_min:
                q=(r['summary_buy'],r['summary_sell'],r['summary_unknown'])
                if any(type(v) is not int or v<0 for v in q):raise ValueError('Invalid aggression counts')
                buy+=q[0];sell+=q[1];unknown+=q[2]
            if key is None or times[i]-since<persistence:
                i+=1
                continue
            if flow_min and key[0]*(buy-sell)-unknown<flow_min:
                i+=1
                continue
            entry=bisect_left(times,times[i]+latency,i+1)
            base=dict(signal_packet=r['packet'],side=direction*key[0],signal_side=key[0],direction=direction,threshold=threshold,
                      flow_min=flow_min,persistence_ms=persistence_ms,horizon_ms=horizon_ms,
                      target_brl=target_brl,stop_brl=stop_brl,target_basis=target_basis,
                      slippage_ticks_per_side=slippage_ticks_per_side,
                      training_approved=False,live_approved=False,executable_pnl=False)
            if entry==len(run):
                output.append(dict(base,status='censored_entry'))
                break
            first=run[entry]
            if first['ask_ticks']-first['bid_ticks']>max_spread_ticks:
                output.append(dict(base,status='rejected_entry_spread'))
                tracked=None
                since=None
                buy=sell=unknown=0
                i=entry+1
                continue
            side=direction*key[0]
            def gross_at(row):
                quote_ticks=(row['bid_ticks']-first['ask_ticks'] if side==1 else first['bid_ticks']-row['ask_ticks'])
                return quote_ticks-2*slippage_ticks_per_side
            reason=None
            trigger=None
            for k in range(entry,len(run)):
                gross=gross_at(run[k])
                net=gross-1
                if net<=-stop_brl:reason='stop'
                elif (net if target_basis=='net' else gross)>=target_brl:reason='target'
                elif times[k]-times[entry]>=horizon:reason='timeout'
                if reason:
                    trigger=k
                    break
            if trigger is None:
                output.append(dict(base,status='censored_exit',entry_packet=first['packet']))
                break
            exit_idx=bisect_left(times,times[trigger]+latency,trigger+1)
            if exit_idx==len(run):
                output.append(dict(base,status='censored_exit',entry_packet=first['packet'],exit_reason=reason))
                break
            last=run[exit_idx]
            gross=gross_at(last)
            net=gross-1
            output.append(dict(base,status='completed',entry_packet=first['packet'],
                               trigger_packet=run[trigger]['packet'],exit_packet=last['packet'],
                               exit_reason=reason,trigger_net_brl=gross_at(run[trigger])-1,
                               gross_quote_brl=gross,net_quote_brl=net,
                               target_realized=(net if target_basis=='net' else gross)>=target_brl,
                               actual_holding_ns=times[exit_idx]-times[entry],
                               fills_verified=False))
            tracked=None
            since=None
            buy=sell=unknown=0
            i=exit_idx+1
    return output
