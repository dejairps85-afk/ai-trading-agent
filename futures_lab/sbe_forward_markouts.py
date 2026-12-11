"""Exploratory forward midquote markouts, not executable P&L or training data.

The signal is known only at its completed window end. Future markouts require
all intervening packet boundaries in the same reconciled OPEN interval.
"""
from fractions import Fraction

DIRECTIONS={"possible_buy_absorption":1,"possible_sell_absorption":-1}


def evaluate_markouts(hypotheses, rows, *, horizons=(32,128,256)):
    horizons=tuple(horizons)
    if not horizons or len(set(horizons))!=len(horizons) or any(type(h) is not int or not 0<h<=4096 for h in horizons):
        raise ValueError("Invalid horizons")
    by_packet={}
    for row in rows:
        seq=row["packet"]
        if type(seq) is not int or seq in by_packet:
            raise ValueError("Invalid or duplicate packet")
        by_packet[seq]=row
    def valid(row, interval):
        if row is None or row.get("security_status")!="OPEN" or row.get("endpoint_reconciled") is not True:
            return False
        if (row.get("interval_start"),row.get("interval_end"))!=interval:
            return False
        b,a=row.get("bid_ticks"),row.get("ask_ticks")
        return type(b) is int and type(a) is int and 0<b<a
    results=[]
    seen=set()
    for signal in hypotheses:
        end=signal["end_packet"]
        label=signal["hypothesis"]
        if label not in DIRECTIONS and label!="none":
            continue
        if type(end) is not int or end in seen:
            raise ValueError("Duplicate or invalid hypothesis endpoint")
        seen.add(end)
        row=by_packet.get(end)
        if row is None:
            continue
        interval=(row.get("interval_start"),row.get("interval_end"))
        if not valid(row,interval):
            continue
        start_mid=row["bid_ticks"]+row["ask_ticks"]
        for h in horizons:
            future=[by_packet.get(p) for p in range(end+1,end+h+1)]
            if not all(valid(r,interval) for r in future):
                continue
            last=future[-1]
            raw=Fraction(last["bid_ticks"]+last["ask_ticks"]-start_mid,2)
            direction=DIRECTIONS.get(label)
            results.append({"signal_end":end,"evaluation_end":end+h,"horizon_packets":h,
                            "hypothesis":label,"raw_mid_move_ticks":str(raw),
                            "signed_mid_move_ticks":str(direction*raw) if direction else None,
                            "executable_pnl":False,"training_approved":False,"live_approved":False})
    return results


def summarize(results):
    groups={}
    for r in results:
        groups.setdefault((r["hypothesis"],r["horizon_packets"]),[]).append(r)
    out=[]
    for (label,h),rs in sorted(groups.items()):
        raw=[Fraction(r["raw_mid_move_ticks"]) for r in rs]
        signed=[Fraction(r["signed_mid_move_ticks"]) for r in rs if r["signed_mid_move_ticks"] is not None]
        out.append({"hypothesis":label,"horizon_packets":h,"observations":len(rs),
                    "mean_raw_ticks":str(sum(raw)/len(raw)),
                    "mean_signed_ticks":str(sum(signed)/len(signed)) if signed else None,
                    "positive_signed":sum(x>0 for x in signed) if signed else None,
                    "zero_signed":sum(x==0 for x in signed) if signed else None,
                    "negative_signed":sum(x<0 for x in signed) if signed else None,
                    "independent_observations_verified":False})
    return out
