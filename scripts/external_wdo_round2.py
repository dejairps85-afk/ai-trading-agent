"""Round 2: observed historical holdout is development data, not independent evidence."""
import json
import sys
from pathlib import Path
import numpy as np
import pandas as pd
from external_wdo_benchmark import prepare, benchmark

def run(path):
    # Original validation enforces source hash and OHLC integrity.
    prepare(path)
    raw = pd.read_parquet(path)
    raw["time"] = pd.to_datetime(raw.time)
    raw["session"] = raw.time.dt.date
    g = raw.groupby("session")
    # Use only completed candles; reset all features at session boundaries.
    raw["r1"] = g.close.pct_change(3)
    raw["r5"] = g.close.pct_change(10)
    raw["range"] = g.close.transform(lambda x: x.pct_change().rolling(10).std())
    raw["body"] = raw.close / g.close.transform(lambda x: x.rolling(20).mean()) - 1
    raw["volume"] = np.log1p(raw.tick_volume) - g.tick_volume.transform(lambda x: np.log1p(x).rolling(20).mean())
    reports = {}
    for horizon in (1,3,5,10):
        d = raw.copy()
        d["target_points"] = g.close.shift(-horizon)-g.open.shift(-1)
        valid = (g.time.shift(-horizon)-raw.time == pd.Timedelta(minutes=horizon)) & (raw.time-g.time.shift(19)==pd.Timedelta(minutes=19))
        # Nonoverlapping positions, fixed clock grid; no future-dependent selection.
        minute = raw.time.dt.hour*60+raw.time.dt.minute
        d = d.loc[valid & (minute % horizon == 0)].dropna(subset=["r1","r5","range","body","volume","target_points"])
        reports[str(horizon)] = benchmark(d,1.0)
    return {"round":2,"exploratory_only":True,"independent_holdout":False,"live_approved":False,"training_approved":False,"horizons":reports}

if __name__ == "__main__":
    print(json.dumps(run(Path(sys.argv[1])),indent=2))
