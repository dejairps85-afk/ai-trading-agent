"""Prepare tick-event research windows; never infer aggressor from participant IDs."""
import argparse
import hashlib
import json
from pathlib import Path
import numpy as np
import pandas as pd

EXPECTED = "29c9c6258eedd7bf6196456c9cfbbf2507c56ac4b6a001ad2b564527f153954a"

def windows(frame, size=100):
    if size < 2:
        raise ValueError("Invalid window")
    output = []
    for (symbol, security), group in frame.groupby(["symbol","security_id"],sort=False):
        tick = 5.0 if symbol.startswith("WIN") else 0.5 if symbol.startswith("WDO") else None
        if tick is None:
            continue
        p = group.price.to_numpy(dtype=float)
        q = group.quantity.to_numpy(dtype=float)
        if not np.isfinite(p).all() or not np.isfinite(q).all() or (p<=0).any() or (q<=0).any():
            raise ValueError("Invalid trade")
        if group.trade_id.isna().any() or group.trade_id.duplicated().any():
            raise ValueError("Missing or duplicate trade identity")
        if not group.timestamp.is_monotonic_increasing:
            raise ValueError("Stored timestamp regression")
        for start in range(0,len(p)-2*size+1,2*size):
            end=start+size
            x=p[start:end]/tick
            v=q[start:end]
            moves=np.diff(x)
            # Price-direction proxy, explicitly NOT aggressor delta.
            proxy=float(np.dot(np.sign(moves),v[1:])/v.sum())
            output.append(dict(symbol=symbol,security_id=int(security),start=start,end=end,label_end=end+size,
                price_change=float(x[-1]-x[0]),price_range=float(np.ptp(x)),volume=float(v.sum()),
                vwap_distance=float(x[-1]-np.average(x,weights=v)),path=float(np.abs(moves).sum()),
                max_quantity=float(v.max()),price_direction_volume_proxy=proxy,
                target_ticks=float((p[end+size-1]-p[end])/tick)))
    return pd.DataFrame(output)

def main():
    p=argparse.ArgumentParser()
    p.add_argument("path",type=Path)
    p.add_argument("--output",type=Path,default=Path("flow-window-audit.json"))
    args=p.parse_args()
    if hashlib.sha256(args.path.read_bytes()).hexdigest()!=EXPECTED:
        raise ValueError("Unexpected source")
    frame=pd.read_parquet(args.path,columns=["symbol","security_id","price","quantity","trade_id","timestamp"])
    report={"source_rows":len(frame),"contracts":{},"aggressor_verified":False,"book_verified":False,"chronology_verified":False,"training_approved":False,"live_approved":False}
    for size in (20,50,100):
        w=windows(frame,size)
        report["contracts"][str(size)]={str(k):int(v) for k,v in w.groupby("symbol").size().items()} if len(w) else {}
    args.output.write_text(json.dumps(report,indent=2))
    print(json.dumps(report,indent=2))

if __name__=="__main__":
    main()
