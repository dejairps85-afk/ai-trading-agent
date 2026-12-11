"""Causal exploratory OFI/imbalance comparison, with nonoverlapping episodes.

Features use only packet boundaries through signal_end. Outcomes begin at
the next packet; no actual order fills or training eligibility are implied.
"""
from fractions import Fraction
from collections import defaultdict

def compare(rows, *, window=128, horizon=256, threshold=Fraction(1,5)):
    if type(window) is not int or type(horizon) is not int or not 1<=window<=4096 or not 1<=horizon<=4096 or not 0<threshold<1:
        raise ValueError("Invalid settings")
    intervals=defaultdict(list)
    seen=set()
    for r in rows:
        p=r["packet"]
        a,b=r["interval_start"],r["interval_end"]
        if any(type(x) is not int for x in (p,a,b)) or not a<p<=b or p in seen:
            raise ValueError("Invalid or repeated packet identity")
        seen.add(p)
        intervals[(a,b)].append(r)
    output=[]
    for (a,b), group in sorted(intervals.items()):
        group.sort(key=lambda r:r["packet"])
        by_seq={r["packet"]:r for r in group}
        for start in range(a+1,b-window-horizon+1,window+horizon+1):
            end=start+window-1
            entry=end+1
            exit_packet=entry+horizon
            episode=[by_seq.get(p) for p in range(start,exit_packet+1)]
            if any(r is None or r.get("security_status")!="OPEN" or r.get("endpoint_reconciled") is not True or type(r.get("bid_ticks")) is not int or type(r.get("ask_ticks")) is not int or not 0<r["bid_ticks"]<r["ask_ticks"] for r in episode):
                continue
            features=episode[:window]
            if any(type(r.get("imbalance_denominator")) is not int or r["imbalance_denominator"]<=0 or type(r.get("imbalance_numerator")) is not int or abs(r["imbalance_numerator"])>r["imbalance_denominator"] or not isinstance(r.get("ofi_proxy"),(list,tuple)) or len(r["ofi_proxy"])!=5 or any(type(v) is not int for v in r["ofi_proxy"]) for r in features):
                continue
            imbalance=sum(Fraction(r["imbalance_numerator"],r["imbalance_denominator"]) for r in features)/window
            ofi=sum(sum(r["ofi_proxy"]) for r in features)
            imb_side=1 if imbalance>=threshold else -1 if imbalance<=-threshold else 0
            ofi_side=(ofi>0)-(ofi<0)
            first,last=episode[window],episode[-1]
            mid=Fraction(last["bid_ticks"]+last["ask_ticks"]-first["bid_ticks"]-first["ask_ticks"],2)
            for name,side in (("imbalance",imb_side),("ranked_ofi_proxy",ofi_side),("agreement",imb_side if imb_side==ofi_side else 0),("flat",0)):
                gross=last["bid_ticks"]-first["ask_ticks"] if side==1 else first["bid_ticks"]-last["ask_ticks"] if side==-1 else 0
                output.append(dict(model=name,side=side,start=start,signal_end=end,entry=entry,exit=exit_packet,imbalance=str(imbalance),ofi_proxy=ofi,mid_move_ticks=str(mid),gross_quote_ticks=gross,net_quote_brl=gross-1 if side else 0,target_50_points=bool(side and gross>=10),training_approved=False,live_approved=False,executable_pnl=False))
    return output
