"""Research targets only: future trade prices are not executable fills."""
def label_windows(rows, *, horizon, threshold_ticks):
    if type(horizon) is not int or horizon<=0 or type(threshold_ticks) is not int or threshold_ticks<=0:
        raise ValueError("Invalid label configuration")
    groups={}
    for row in rows:
        start,end,price=(row[k] for k in ("start_ns","end_ns","end_ticks"))
        if any(type(v) is not int for v in (start,end,price)) or not 0<=start<end or price<=0:
            raise ValueError("Invalid observation")
        groups.setdefault((row["symbol"],row["security_id"]),[]).append(dict(row))
    result=[]
    for items in groups.values():
        items.sort(key=lambda r:r["start_ns"])
        for a,b in zip(items,items[1:]):
            if b["start_ns"]<a["end_ns"]:
                raise ValueError("Overlapping observations")
        for i,row in enumerate(items):
            segment=items[i:i+horizon+1]
            if len(segment)!=horizon+1:
                break
            duration=row["end_ns"]-row["start_ns"]
            if any(b["start_ns"]!=a["end_ns"] or b["end_ns"]-b["start_ns"]!=duration for a,b in zip(segment,segment[1:])):
                continue
            future=segment[-1]
            move=future["end_ticks"]-row["end_ticks"]
            result.append(dict(row,label_end_ns=future["end_ns"],target_ticks=move,
                target_direction=1 if move>=threshold_ticks else -1 if move<=-threshold_ticks else 0,
                training_approved=False))
    return tuple(sorted(result,key=lambda r:(r["start_ns"],r["symbol"],r["security_id"])))
