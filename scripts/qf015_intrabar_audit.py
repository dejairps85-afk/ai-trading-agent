"""QF015: audit first-minute target/stop touch ambiguity using real Profit trades.

Read-only research, not an execution simulator. Raw trade prices do not prove
fills, queue priority, or bracket activation; minute-stamped fills lack seconds.
"""
import argparse
import csv
import hashlib
import json
from collections import Counter
from datetime import date
from decimal import Decimal
from pathlib import Path

LABELS = {"Buyer", "Seller", "RLP", "Auction", "Cross Trade"}
SPECS = {"WIN": (Decimal("5"), Decimal("100"), Decimal("50")),
         "WDO": (Decimal("0.5"), Decimal("10"), Decimal("5"))}


def sha256(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def clock(s):
    if len(s) != 8 or s[2] != ":" or s[5] != ":" or not (s[:2]+s[3:5]+s[6:]).isdigit():
        raise ValueError("invalid time")
    h, m, sec = map(int, s.split(":"))
    if h > 23 or m > 59 or sec > 59:
        raise ValueError("invalid clock")
    return h*3600 + m*60 + sec


def grid_price(value, tick):
    p = Decimal(str(value))
    if not p.is_finite() or p <= 0 or p % tick:
        raise ValueError("off-grid price")
    return p


def read_minutes(source, day, symbol, tick, wanted):
    path = Path(source["path"])
    if sha256(path) != source["sha256"]:
        raise ValueError("raw hash mismatch")
    prev = 86400
    count = 0
    seconds = {}
    with path.open(encoding="cp1252", newline="") as f:
        for sym,d,t,b,p,q,s,label in csv.reader(f, delimiter=";", strict=True):
            if sym != symbol or d != date.fromisoformat(day).strftime("%m/%d/%Y") or label not in LABELS:
                raise ValueError("source mismatch")
            sec = clock(t)
            if sec > prev:
                raise ValueError("raw timestamps must be descending")
            prev = sec
            price = grid_price(p, tick)
            if int(q) <= 0 or not b.strip() or not s.strip():
                raise ValueError("invalid raw trade")
            count += 1
            if sec//60 not in wanted:
                continue
            if sec not in seconds:
                seconds[sec] = [price, price]
            else:
                seconds[sec][0] = min(seconds[sec][0], price)
                seconds[sec][1] = max(seconds[sec][1], price)
    if count != source["rows"] or sha256(path) != source["sha256"]:
        raise ValueError("raw count or hash mismatch")
    return seconds


def classify(seconds, minute, side, entry, target_distance, stop_distance):
    """All labels; aggregate per second rather than inventing within-second order."""
    target = entry + side*target_distance
    stop = entry - side*stop_distance
    first_target = first_stop = None
    seen = 0
    for sec in range(minute*60, minute*60+60):
        if sec not in seconds:
            continue
        seen += 1
        lo, hi = seconds[sec]
        t = hi >= target if side == 1 else lo <= target
        s = lo <= stop if side == 1 else hi >= stop
        if t and first_target is None:
            first_target = sec
        if s and first_stop is None:
            first_stop = sec
    if not seen:
        status = "no_prints"
    elif first_target is None and first_stop is None:
        status = "neither_threshold"
    elif first_stop is None:
        status = "target_only"
    elif first_target is None:
        status = "stop_only"
    elif first_target == first_stop:
        status = "both_same_second"
    elif first_target < first_stop:
        status = "both_target_first"
    else:
        status = "both_stop_first"
    return {"status": status, "seconds_with_prints": seen,
            "first_target_second": first_target, "first_stop_second": first_stop,
            "target": str(target), "stop": str(stop)}


def run(m):
    if (m.get("timezone") != "America/Sao_Paulo" or
        m.get("research_authorized") is not True or
        not str(m.get("rights_reference", "")).strip()):
        raise ValueError("source authorization/timezone required")
    if m.get("strategy") != "QF013_F3_M1" or m.get("fill_time_precision") != "minute":
        raise ValueError("only frozen QF013 F3 minute-stamped exports")
    if type(m.get("synthetic")) is not bool:
        raise ValueError("synthetic flag required")
    grouped = {}
    ids = set()
    total = Counter()
    for t in m["trades"]:
        ident = t["id"]
        if ident in ids:
            raise ValueError("duplicate trade id")
        ids.add(ident)
        asset, day, symbol = t["asset"], t["day"], t["symbol"]
        tick, gain, stop = SPECS[asset]
        if not symbol.startswith(asset) or t["side"] not in (-1,1) or t["quantity"] != 1:
            raise ValueError("unexpected contract/side/quantity")
        e, x = clock(t["entry_time"]), clock(t["exit_time"])
        if e%60 or x%60 or x < e or x >= 14*3600+120 or e < 9*3600+15*60:
            raise ValueError("invalid minute-stamped fills")
        p = grid_price(t["entry_price"], tick)
        grid_price(t["exit_price"], tick)
        total[asset] += 1
        grouped.setdefault((day,symbol,asset), []).append((ident,e//60,x//60,t["side"],p))
    rows = []
    audits = []
    for (day,symbol,asset), trades in sorted(grouped.items()):
        source = m["sources"][day][symbol]
        wanted = {e for _,e,x,_,_ in trades if e == x}
        tick,gain,stop = SPECS[asset]
        seconds = read_minutes(source,day,symbol,tick,wanted)
        audits.append({"day":day,"symbol":symbol,"sha256":source["sha256"],"rows":source["rows"]})
        for ident,e,x,side,p in trades:
            if e == x:
                rows.append({"id":ident,"asset":asset,"day":day,"symbol":symbol,
                             "entry_minute":e,**classify(seconds,e,side,p,gain,stop)})
    summary = {}
    for asset,n in sorted(total.items()):
        counts = Counter(r["status"] for r in rows if r["asset"] == asset)
        summary[asset] = {"all_trades":n,"same_minute":sum(counts.values()),"touch_classes":dict(counts)}
    return {"research_only":True,"synthetic":m["synthetic"],"strategy":m["strategy"],
            "order_permission":False,"execution_pnl_available":False,
            "limitations":["minute timestamps cannot establish bracket activation time",
                           "same-second order unknown; no quote/book or fill model",
                           "threshold touches include all reported trade labels",
                           "raw coverage requires independent source audit"],
            "source_audits":audits,"summary":summary,"same_minute_trades":rows}


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("manifest", type=Path)
    a = p.parse_args()
    print(json.dumps(run(json.loads(a.manifest.read_text(encoding="utf-8"))),indent=2))
