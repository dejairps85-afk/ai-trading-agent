"""Paired direction diagnostic on identical entry and exit quote observations."""
from fractions import Fraction

def compare(episodes, rows):
    by_packet={r["packet"]:r for r in rows}
    if len(by_packet)!=len(rows):raise ValueError("Duplicate rows")
    result=[]
    previous_exit=None
    for e in episodes:
        sig,entry,exit=(e[k] for k in ("signal_packet","entry_packet","exit_packet"))
        side=e["side"]
        if type(side) is not int or side not in (-1,1) or not sig<entry<exit or (previous_exit is not None and sig<=previous_exit):
            raise ValueError("Invalid or overlapping episodes")
        s,a,b=(by_packet[p] for p in (sig,entry,exit))
        if any(r.get("endpoint_reconciled") is not True or r.get("security_status")!="OPEN" for r in (s,a,b)):
            raise ValueError("Invalid book state")
        if len({(r["interval_start"],r["interval_end"]) for r in (s,a,b)})!=1:
            raise ValueError("Cross-interval episode")
        def mid2(r):
            bid,ask=r["bid_ticks"],r["ask_ticks"]
            if type(bid) is not int or type(ask) is not int or not 0<bid<ask:raise ValueError("Invalid quote")
            return bid+ask
        drift=side*(mid2(a)-mid2(s))
        move=side*(mid2(b)-mid2(a))
        original=b["bid_ticks"]-a["ask_ticks"] if side==1 else a["bid_ticks"]-b["ask_ticks"]
        inverse=a["bid_ticks"]-b["ask_ticks"] if side==1 else b["bid_ticks"]-a["ask_ticks"]
        spread=a["ask_ticks"]-a["bid_ticks"]+b["ask_ticks"]-b["bid_ticks"]
        if original+inverse!=-spread or 2*original!=move-spread:raise ValueError("Quote identity mismatch")
        result.append(dict(signal_packet=sig,entry_packet=entry,exit_packet=exit,
                           signal_side=side,signal_to_entry_mid_twice_ticks=drift,
                           signed_future_mid_twice_ticks=move,round_trip_spread_twice_ticks=spread,
                           original_net_brl=original-1,inverse_net_brl=inverse-1,
                           original_stress_net_brl=original-3,inverse_stress_net_brl=inverse-3,
                           training_approved=False,live_approved=False,executable_pnl=False))
        previous_exit=exit
    return result

def summarize(rows):
    n=len(rows)
    return dict(episodes=n,mid_direction_correct=sum(r["signed_future_mid_twice_ticks"]>0 for r in rows),
                mid_direction_wrong=sum(r["signed_future_mid_twice_ticks"]<0 for r in rows),
                mid_unchanged=sum(r["signed_future_mid_twice_ticks"]==0 for r in rows),
                signed_signal_to_entry_mid_ticks=str(Fraction(sum(r["signal_to_entry_mid_twice_ticks"] for r in rows),2)),
                signed_future_mid_ticks=str(Fraction(sum(r["signed_future_mid_twice_ticks"] for r in rows),2)),
                spread_cost_ticks=str(Fraction(sum(r["round_trip_spread_twice_ticks"] for r in rows),2)),
                original_net_brl=sum(r["original_net_brl"] for r in rows),
                inverse_net_brl=sum(r["inverse_net_brl"] for r in rows),
                original_stress_net_brl=sum(r["original_stress_net_brl"] for r in rows),
                inverse_stress_net_brl=sum(r["inverse_stress_net_brl"] for r in rows),
                training_approved=False,live_approved=False,executable_pnl=False)
