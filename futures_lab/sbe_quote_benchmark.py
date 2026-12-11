"""Conservative quote-crossing benchmark; not fills or executable backtest.

Entry is at the next observed packet or later. Exit crosses the opposite
quote. No queue, depth, slippage or fill guarantee is implied.
"""
from decimal import Decimal
from .sbe_forward_markouts import DIRECTIONS


def quote_benchmark(hypotheses, rows, *, horizons=(32,128,256),
                    latency_packets=1, tick_value_brl=Decimal("1.00"),
                    round_trip_brl=Decimal("1.00"), slippage_ticks_per_side=0):
    if type(latency_packets) is not int or latency_packets<1:
        raise ValueError("Positive packet latency required")
    if type(slippage_ticks_per_side) is not int or slippage_ticks_per_side<0:
        raise ValueError("Invalid slippage")
    if not all(isinstance(v,Decimal) and v.is_finite() for v in (tick_value_brl,round_trip_brl)) or tick_value_brl<=0 or round_trip_brl<0:
        raise ValueError("Invalid costs")
    horizons=tuple(horizons)
    if not horizons or len(set(horizons))!=len(horizons) or any(type(h) is not int or not 0<h<=4096 for h in horizons):
        raise ValueError("Invalid horizons")
    by_packet={}
    for row in rows:
        p=row["packet"]
        if type(p) is not int or p in by_packet:
            raise ValueError("Duplicate or invalid packet")
        by_packet[p]=row
    def valid(r,interval):
        if not r or r.get("security_status")!="OPEN" or r.get("endpoint_reconciled") is not True:
            return False
        if (r.get("interval_start"),r.get("interval_end"))!=interval:
            return False
        b,a=r.get("bid_ticks"),r.get("ask_ticks")
        return type(b) is int and type(a) is int and 0<b<a
    out=[]
    seen=set()
    for sig in hypotheses:
        end=sig["end_packet"]
        label=sig["hypothesis"]
        if label not in DIRECTIONS and label!="none":
            continue
        if type(end) is not int or end in seen:
            raise ValueError("Duplicate or invalid signal")
        seen.add(end)
        start=by_packet.get(end)
        if not start:
            continue
        interval=(start.get("interval_start"),start.get("interval_end"))
        if not valid(start,interval):
            continue
        entry=end+latency_packets
        for h in horizons:
            exit_packet=entry+h
            if not all(valid(by_packet.get(p),interval) for p in range(end+1,exit_packet+1)):
                continue
            first,last=by_packet[entry],by_packet[exit_packet]
            for side in ((DIRECTIONS[label],) if label in DIRECTIONS else (1,-1)):
                gross=(last["bid_ticks"]-first["ask_ticks"] if side==1 else first["bid_ticks"]-last["ask_ticks"])
                adjusted=gross-2*slippage_ticks_per_side
                net=Decimal(adjusted)*tick_value_brl-round_trip_brl
                out.append(dict(hypothesis=label,side="buy" if side==1 else "sell",signal_end=end,
                                entry_packet=entry,exit_packet=exit_packet,horizon_packets=h,
                                gross_quote_ticks=gross,net_quote_brl=str(net),
                                round_trip_brl=str(round_trip_brl),slippage_ticks_per_side=slippage_ticks_per_side,
                                fills_verified=False,executable_pnl=False,training_approved=False,live_approved=False))
    return out
