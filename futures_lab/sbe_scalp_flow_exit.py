"""Research-only scalping benchmark with causal level/flow signals and quote-triggered exits.

A level is not an individual order or executed trade. Sending timestamps are
not receive or order execution timestamps. Never use a future row for a signal.
"""
from bisect import bisect_left
from collections import deque


def evaluate(rows, *, threshold=250, persistence_ms=50, horizon_ms=1000,
             latency_ms=10, max_distance_ticks=5, max_spread_ticks=2, flow_min=0,
             target_brl=4, stop_brl=3, target_basis='net', slippage_ticks_per_side=0, direction=1, flow_exit_min=0, flow_window_ms=100, stall_ms=50,
             max_progress_ticks=1, reverse_on_flow=False):
    if type(direction) is not int or direction not in (-1,1):raise ValueError('Invalid direction')
    if type(flow_exit_min) is not int or flow_exit_min<0 or type(flow_window_ms) is not int or flow_window_ms<=0 or type(stall_ms) is not int or stall_ms<=0 or type(max_progress_ticks) is not int or max_progress_ticks<0 or type(reverse_on_flow) is not bool or (reverse_on_flow and not flow_exit_min):raise ValueError('Invalid flow exit settings')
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
            def leg(signal, side, reversal=False):
                base=dict(signal_packet=run[signal]['packet'],side=side,signal_side=key[0],
                          direction=direction,threshold=threshold,flow_min=flow_min,
                          persistence_ms=persistence_ms,horizon_ms=horizon_ms,
                          target_brl=target_brl,stop_brl=stop_brl,target_basis=target_basis,
                          slippage_ticks_per_side=slippage_ticks_per_side,flow_exit_min=flow_exit_min,
                          flow_window_ms=flow_window_ms,stall_ms=stall_ms,
                          max_progress_ticks=max_progress_ticks,reverse_on_flow=reverse_on_flow,
                          reversal_leg=reversal,training_approved=False,live_approved=False,executable_pnl=False)
                entry=bisect_left(times,times[signal]+latency,signal+1)
                if entry==len(run):
                    output.append(dict(base,status='censored_entry'))
                    return len(run),None
                first=run[entry]
                if first['ask_ticks']-first['bid_ticks']>max_spread_ticks:
                    output.append(dict(base,status='rejected_entry_spread'))
                    return entry,None
                mid0=first['bid_ticks']+first['ask_ticks']
                def gross_at(row):
                    quote_ticks=(row['bid_ticks']-first['ask_ticks'] if side==1 else first['bid_ticks']-row['ask_ticks'])
                    return quote_ticks-2*slippage_ticks_per_side
                reason=trigger=None
                window=deque()
                delta=0
                for k in range(entry,len(run)):
                    row=run[k]
                    gross=gross_at(row)
                    net=gross-1
                    if flow_exit_min:
                        # Only events strictly after entry are used.
                        if k>entry:
                            q=(row['summary_buy'],row['summary_sell'],row['summary_unknown'])
                            if any(type(v) is not int or v<0 for v in q):raise ValueError('Invalid aggression counts')
                            adverse=-side*(q[0]-q[1])-q[2]
                            window.append((times[k],adverse))
                            delta+=adverse
                        while window and window[0][0]<times[k]-flow_window_ms*1000000:
                            delta-=window.popleft()[1]
                    progress=side*(row['bid_ticks']+row['ask_ticks']-mid0)
                    if net<=-stop_brl:reason='emergency_stop'
                    elif (net if target_basis=='net' else gross)>=target_brl:reason='target'
                    elif flow_exit_min and times[k]-times[entry]>=stall_ms*1000000 and progress<=2*max_progress_ticks and delta>=flow_exit_min:
                        reason='flow_invalidation'
                    elif times[k]-times[entry]>=horizon:reason='timeout'
                    if reason:
                        trigger=k
                        break
                if trigger is None:
                    output.append(dict(base,status='censored_exit',entry_packet=first['packet']))
                    return len(run),None
                exit_idx=bisect_left(times,times[trigger]+latency,trigger+1)
                if exit_idx==len(run):
                    output.append(dict(base,status='censored_exit',entry_packet=first['packet'],exit_reason=reason))
                    return len(run),None
                gross=gross_at(run[exit_idx])
                net=gross-1
                output.append(dict(base,status='completed',entry_packet=first['packet'],
                                   trigger_packet=run[trigger]['packet'],exit_packet=run[exit_idx]['packet'],
                                   exit_reason=reason,trigger_net_brl=gross_at(run[trigger])-1,
                                   gross_quote_brl=gross,net_quote_brl=net,
                                   target_realized=(net if target_basis=='net' else gross)>=target_brl,
                                   actual_holding_ns=times[exit_idx]-times[entry],
                                   adverse_delta_at_trigger=delta,progress_twice_ticks_at_trigger=progress,
                                   fills_verified=False))
                return exit_idx,reason
            side=direction*key[0]
            end,reason=leg(i,side)
            if reverse_on_flow and reason=='flow_invalidation':
                # At most one reversal, only after flat and fresh opposite flow.
                # No assumption that the first exit also opens the new position.
                fresh=0
                j=end
                for j in range(end+1,len(run)):
                    if times[j]-times[end]>flow_window_ms*1000000:break
                    q=(run[j]['summary_buy'],run[j]['summary_sell'],run[j]['summary_unknown'])
                    if any(type(v) is not int or v<0 for v in q):raise ValueError('Invalid aggression counts')
                    fresh+=-side*(q[0]-q[1])-q[2]
                    if fresh>=flow_exit_min and run[j]['ask_ticks']-run[j]['bid_ticks']<=max_spread_ticks:
                        end,_=leg(j,-side,reversal=True)
                        break
                # No reuse of observations made while looking for reversal.
                end=max(end,j)
            tracked=None
            since=None
            buy=sell=unknown=0
            i=end+1
    return output
