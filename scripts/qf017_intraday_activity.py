"""QF017: historical intraday activity audit; not a liquidity or execution model."""
import argparse
import csv
import json
from collections import defaultdict, Counter
from datetime import date
from decimal import Decimal
from pathlib import Path
from qf015_intrabar_audit import clock, grid_price, sha256

# Brasília clock; half-open windows. No claim about exchange closing hours.
BOUNDS = (540,555,600,660,720,780,840,900,960,1020,1030)
TICKS = {"WIN":Decimal(5),"IND":Decimal(5),
         "WDO":Decimal("0.5"),"DOL":Decimal("0.5")}
LABELS = {"Buyer","Seller","RLP","Auction","Cross Trade"}
FEE = {"WIN":Decimal("0.51"),"WDO":Decimal("2.40")}
VALUE = {"WIN":Decimal("0.20"),"WDO":Decimal(10)}

def bucket(minute):
    for a,b in zip(BOUNDS,BOUNDS[1:]):
        if a<=minute<b:
            return a,b
    return None

def name(a,b):
    return f"{a//60:02}:{a%60:02}-{b//60:02}:{b%60:02}"

def scan(source,day,symbol,asset):
    path=Path(source["path"])
    if sha256(path)!=source["sha256"]:
        raise ValueError("source hash mismatch")
    tick=TICKS[asset]
    minutes={}
    counts=Counter()
    prev=86400
    earliest=latest=None
    with path.open(encoding="cp1252",newline="") as f:
        for sym,d,t,b,p,q,s,label in csv.reader(f,delimiter=";",strict=True):
            if sym!=symbol or d!=date.fromisoformat(day).strftime("%m/%d/%Y") or label not in LABELS:
                raise ValueError("source mismatch")
            sec=clock(t)
            if sec>prev:
                raise ValueError("ascending timestamps")
            prev=sec
            earliest=sec if earliest is None else min(earliest,sec)
            latest=sec if latest is None else max(latest,sec)
            price=grid_price(p,tick)
            qty=int(q)
            if qty<=0 or not b.strip() or not s.strip():
                raise ValueError("invalid trade")
            counts[label]+=1
            m=sec//60
            if bucket(m) is None:
                continue
            a=minutes.setdefault(m,{"trades":0,"contracts":0,"buy":0,"sell":0,"large":0,"lo":price,"hi":price})
            a["trades"]+=1
            a["contracts"]+=qty
            if label in ("Buyer","Seller"):
                a["buy" if label=="Buyer" else "sell"]+=qty
                if qty>=(250 if asset in ("WIN","WDO") else 50):
                    a["large"]+=qty
            a["lo"]=min(a["lo"],price)
            a["hi"]=max(a["hi"],price)
    if sum(counts.values())!=source["rows"] or sha256(path)!=source["sha256"]:
        raise ValueError("source count/hash mismatch")
    windows={}
    for a,b in zip(BOUNDS,BOUNDS[1:]):
        obs=[minutes[m] for m in range(a,b) if m in minutes]
        totals={k:sum(x[k] for x in obs) for k in ("trades","contracts","buy","sell","large")}
        windows[name(a,b)]={**totals,"scheduled_minutes":b-a,"minutes_with_prints":len(obs),
            "all_minutes_have_prints":len(obs)==b-a,
            "trades_per_observed_minute":totals["trades"]/len(obs) if obs else None,
            "contracts_per_observed_minute":totals["contracts"]/len(obs) if obs else None,
            "mean_observed_minute_range_ticks":float(sum((x["hi"]-x["lo"])/tick for x in obs)/len(obs)) if obs else None}
    return {"first_second":earliest,"last_second":latest,"source_labels":dict(counts),"windows":windows,
            "source_sha256":source["sha256"]}

def pnl(trades,asset):
    """Group closed one-contract trades by entry clock. Export fills already include slippage."""
    groups=defaultdict(list)
    ids=set()
    previous_exit=-1
    for t in sorted(trades,key=lambda x:clock(x["entry_time"])):
        entry=clock(t["entry_time"]); exit_=clock(t["exit_time"])
        if t["id"] in ids or t["side"] not in (-1,1) or t["quantity"]!=1 or exit_<entry or entry<previous_exit:
            raise ValueError("duplicate/overlapping/invalid trade")
        ids.add(t["id"]); previous_exit=exit_
        p=grid_price(t["entry_price"],TICKS[asset]); q=grid_price(t["exit_price"],TICKS[asset])
        win=bucket(entry//60)
        if win is None:
            raise ValueError("entry outside study windows")
        gross=(q-p)*t["side"]*VALUE[asset]
        groups[name(*win)].append(gross-FEE[asset])
    return {k:{"operations":len(v),"net_brl":str(sum(v)),"mean_net_brl":str(sum(v)/len(v)),
                "wins":sum(x>0 for x in v),"losses":sum(x<0 for x in v),
                "ties":sum(x==0 for x in v)} for k,v in groups.items()}

def run(m):
    ref=m.get("rights_reference")
    if (type(m.get("synthetic")) is not bool or m.get("research_authorized") is not True
        or not isinstance(ref,str) or not ref.strip() or m.get("timezone")!="America/Sao_Paulo"):
        raise ValueError("research scope/timezone required")
    out=[]; seen=set()
    for item in m["sessions"]:
        day,symbol,asset=item["day"],item["symbol"],item["asset"]
        if asset not in TICKS or not symbol.startswith(asset) or (day,symbol) in seen:
            raise ValueError("invalid/duplicate contract session")
        seen.add((day,symbol))
        row={"day":day,"symbol":symbol,"asset":asset,**scan(item["source"],day,symbol,asset)}
        if "trades" in item:
            if asset not in FEE or item.get("fills_include_slippage") is not True or not item.get("scenario"):
                raise ValueError("explicit fill convention and scenario required")
            row["scenario"]=item["scenario"]
            row["closed_trade_pnl_by_entry"]=pnl(item["trades"],asset)
        out.append(row)
    return {"research_only":True,"synthetic":m["synthetic"],"order_permission":False,
            "liquidity_verified":False,"complete_source_verified":False,
            "notes":["prints and volume are activity proxies, not spread/depth",
                     "missing minutes are not proof of inactivity",
                     "absent PnL windows are not proof of no signals or no trades",
                     "hour buckets are descriptive, not independent restricted-hours backtests"],
            "sessions":out}

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("manifest",type=Path)
    print(json.dumps(run(json.loads(p.parse_args().manifest.read_text(encoding="utf-8"))),indent=2))
