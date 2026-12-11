"""Exploratory daily forecasts; never promotes or deploys models."""
import argparse
import json
import math
from datetime import date
from collections import Counter
from pathlib import Path

def sign(x):
    return (x > 0) - (x < 0)

def samples(rows, family):
    days = {}
    for row in rows:
        if not row["symbol"].startswith(family):
            continue
        day = date.fromisoformat(row["date"])
        bucket = days.setdefault(day, {})
        symbol = row["symbol"]
        if symbol in bucket and bucket[symbol] != row:
            raise ValueError("Conflicting daily records")
        bucket[symbol] = row
    out = []
    dates = sorted(days)
    def valid(r):
        try:
            o,h,l,c,n = (float(r[k]) for k in ("open","high","low","close","trade_count"))
            return all(math.isfinite(x) and x > 0 for x in (o,h,l,c,n)) and l <= min(o,c) <= max(o,c) <= h
        except (KeyError, ValueError, TypeError):
            return False
    for a,b in zip(dates, dates[1:]):
        if (b-a).days > 4:
            continue
        candidates = [r for r in days[a].values() if valid(r)]
        if not candidates:
            continue
        prev = max(candidates,key=lambda r:(float(r["trade_count"]),r["symbol"]))
        nxt = days[b].get(prev["symbol"])
        if nxt is None or not valid(nxt):
            continue
        x = float(prev["close"])/float(prev["open"])-1
        y = float(nxt["close"])/float(nxt["open"])-1
        out.append((a,b,x,sign(y),y))
    return out

def evaluate(rows, family, minimum=8):
    data = samples(rows,family)
    predictions = []
    for a,b,x,y,ret in data:
        train = [s for s in data if s[1] < a]
        if len(train) < minimum:
            continue
        counts = Counter(s[3] for s in train)
        baseline = max(counts,key=lambda k:(counts[k],-abs(k),k))
        centers = {k:sum(s[2] for s in train if s[3]==k)/n for k,n in counts.items()}
        pred = min(centers,key=lambda k:(abs(x-centers[k]),-counts[k],abs(k),k))
        predictions.append({"date":str(b),"feature_date":str(a),"train_size":len(train),"actual":y,"centroid":pred,"baseline":baseline,"gross_return":pred*ret})
    n = len(predictions)
    return {"samples":len(data),"predictions":predictions,"count":n,
            "accuracy":sum(p["actual"]==p["centroid"] for p in predictions)/n if n else None,
            "baseline_accuracy":sum(p["actual"]==p["baseline"] for p in predictions)/n if n else None}

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("daily_json",type=Path)
    args = parser.parse_args()
    source = json.loads(args.daily_json.read_text())
    if source.get("kind") != "daily_summary":
        raise ValueError("Expected daily summary")
    print(json.dumps({"kind":"exploratory_daily_walk_forward","publication_verified":False,"training_approved":False,"live_approved":False,"results":{f:evaluate(source["rows"],f) for f in ("WIN","WDO")}},indent=2))

if __name__ == "__main__":
    main()
