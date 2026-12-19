"""Offline reconstruction only. Never labels a range query as proof."""
import gzip
import json
import sys
from collections import Counter, defaultdict
from datetime import datetime
from statistics import median
from start21 import pinned
from session21 import MINI, FULL, PAIR, CLOCK_SHIFT, Mt5ShadowRunner, session_window
from qf_mt5_calibration_shadow import _predict
from qf_mt5_data_profile import build_bins, candidates, feature_vectors
from gate import EXPERIMENT_CUT


def reconstruct(lines, model, shift=CLOCK_SHIFT, day="2026-12-17"):
    events = {s:{} for s in (MINI,FULL)}
    offsets = defaultdict(list)
    queries = Counter()
    first, last = {}, {}
    for line in lines:
        p = json.loads(line)
        s = p["symbol"]
        receipt = datetime.fromisoformat(p["received_utc"]).timestamp()
        queries[s] += 1
        if receipt < last.get(s,0):
            raise ValueError("receipt regression")
        first.setdefault(s,receipt)
        last[s] = receipt
        batch = Counter()
        for values in p["ticks"]:
            row = dict(zip(p["fields"],values,strict=True))
            key = Mt5ShadowRunner._key(row)
            batch[key] += 1
            events[s].setdefault((key,batch[key]),(receipt,row))
        if batch:
            offsets[s].append(receipt-max(key[0] for key in batch)/1000)
    if len(first)!=2:
        raise ValueError("incomplete pair")
    start = session_window(day)["start_epoch_raw"]
    bins = {}
    seen = defaultdict(list)
    result = {"queries":dict(queries), "coverage_proven":False, "dispatchable":0}
    for s in (MINI,FULL):
        rows = []
        for received,r in events[s].values():
            epoch = r["time_msc"]/1000+shift
            cutoff = (int(epoch)//10+1)*10
            seen[s,cutoff].append(received)
            rows.append(r)
        profile = build_bins(sorted(rows,key=lambda r:r["time_msc"]),symbol=s,
            role="mini" if s==MINI else "full",shift_seconds=shift,
            hypothesis="historical_diagnostic",session_date=day)
        bins[s] = profile["bins"]
        result[s] = dict(rows=len(rows),bins=len(bins[s]),
            median_raw_lag=round(median(offsets[s]),3) if offsets[s] else None)
    scores = []
    counts = Counter()
    for k,side in candidates(bins[MINI]).items():
        cutoff = int(start + k-33300+10)
        if cutoff-10 < max(first.values()) or cutoff+1 > min(last.values()):
            counts["outside_capture"]+=1
            continue
        v = feature_vectors(bins[MINI],bins[FULL],k,side)[PAIR]
        if v is None:
            counts["missing_full"]+=1
            continue
        if any(not seen[s,cutoff] or max(seen[s,cutoff])>=cutoff+1 for s in (MINI,FULL)):
            counts["late_or_missing"]+=1
            continue
        scores.append(_predict(model,v))
    result.update(counts)
    result.update(diagnostic_scores=len(scores),at_cut=sum(x>=EXPERIMENT_CUT for x in scores),
                  maximum=round(max(scores),6) if scores else None)
    return result


if __name__ == "__main__":
    model = pinned(sys.argv[1])[PAIR][0]
    for i,path in enumerate(sys.argv[2:]):
        with gzip.open(path,"rt",encoding="utf8") as f:
            print(i,json.dumps(reconstruct(f,model),sort_keys=True))
