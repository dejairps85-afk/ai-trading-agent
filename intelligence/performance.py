"""Clear Demo historical deals: strict position reconciliation, never an order API."""
import argparse
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
import hashlib
import json
import math
import os
from pathlib import Path
import re
import time

SERVER = "ClearInvestimentos-DEMO"
MAGIC = 26121755  # original demo_dispatch.py; not a version identifier
SP = timezone(timedelta(hours=-3))
ALLOWED = re.compile(r"^(WIN|WDO)[A-Z]\d{2}$")
MAX_POSITIONS = 5000
SCHEMA = "qfi-demo-closed-v1"


def canonical(data):
    return hashlib.sha256(json.dumps(data,sort_keys=True,separators=(",",":"),ensure_ascii=False,allow_nan=False).encode()).hexdigest()


def dec(v):
    if type(v) not in (float,int,str):
        raise ValueError("invalid_number")
    z=Decimal(str(v))
    if not z.is_finite(): raise ValueError("nonfinite")
    return z


def verify(api, login):
    a=api.account_info()
    t=api.terminal_info()
    if (not a or not t or not t.connected or type(a.trade_mode) is not int or a.trade_mode!=0
        or a.server!=SERVER or a.currency!="BRL" or a.login!=login or type(login) is not int or login<=0):
        raise ValueError("demo_identity")
    return a.login,a.server,a.trade_mode,a.currency


def reconcile(rows, position, shift):
    """All deals of one position, no reversals, mixed ownership or incomplete closes."""
    if not rows: raise ValueError("empty_position")
    rows=sorted(rows,key=lambda x:(x.time_msc,x.ticket))
    symbol=rows[0].symbol
    if not ALLOWED.fullmatch(symbol): raise ValueError("symbol")
    seen=set(); net=Decimal(0); gross=Decimal(0); costs=Decimal(0); volume=Decimal(0)
    opened=False; closed=False; side=None
    entries=[]; exits=[]
    for d in rows:
        if (d.position_id!=position or d.magic!=MAGIC or d.symbol!=symbol or
            type(d.ticket) is not int or d.ticket<=0 or d.ticket in seen or d.type not in (0,1)
            or d.entry not in (0,1) or type(d.time_msc) is not int or d.time_msc<=0):
            raise ValueError("mixed_or_unsupported_position")
        seen.add(d.ticket)
        v=dec(d.volume); p=dec(d.price)
        if v<=0 or p<=0 or v!=v.to_integral_value() or closed:
            raise ValueError("volume_or_reopened")
        direction=1 if d.type==0 else -1
        if d.entry==0:
            if opened and direction!=side: raise ValueError("reversal")
            if not opened: side=direction; opened=True
            net+=v*direction; volume+=v; entries.append((v,p))
        else:
            if not opened or direction==side or abs(net)<v: raise ValueError("missing_entry_or_overclose")
            net+=v*direction; exits.append((v,p))
            if net==0: closed=True
        gross+=dec(d.profit)
        costs+=dec(d.commission)+dec(d.swap)+dec(d.fee)
    if not closed or net!=0: raise ValueError("not_flat")
    money=lambda x: float(x.quantize(Decimal(".01")))
    avg=lambda values: float(sum(v*p for v,p in values)/sum(v for v,p in values))
    return {"symbol":symbol,"side":"buy" if side==1 else "sell","volume":int(volume),
            "opened":rows[0].time_msc/1000+shift,"closed":rows[-1].time_msc/1000+shift,
            "gross":money(gross),"charges":money(costs),"net":money(gross+costs),
            "entry":avg(entries),"exit":avg(exits),"deals":len(rows)}


def collect(api, login, start, end, shift, now=None):
    """Query date range, then complete history per position. Fail closed on identity changes."""
    now=time.time() if now is None else now
    if (type(shift) is not int or shift not in (0,10800) or not start<end or end>now
        or end-start>366*86400): raise ValueError("period_or_clock")
    identity=verify(api,login)
    rawstart=datetime.fromtimestamp(start-shift,timezone.utc)
    rawend=datetime.fromtimestamp(end-shift,timezone.utc)
    allrows=api.history_deals_get(rawstart,rawend)
    if allrows is None or verify(api,login)!=identity: raise ValueError("history_unavailable")
    # Include every in-window position touched by our magic. Query its full history without a magic filter.
    ids=sorted({d.position_id for d in allrows if d.magic==MAGIC and ALLOWED.fullmatch(d.symbol or "") and d.position_id>0})
    if len(ids)>MAX_POSITIONS: raise ValueError("too_many_positions")
    closed=[]; excluded=defaultdict(int); active=api.positions_get()
    if active is None or verify(api,login)!=identity: raise ValueError("positions_unavailable")
    active_ids={p.identifier for p in active}
    unattributed=sum(1 for d in allrows if d.magic==MAGIC and
                     (not ALLOWED.fullmatch(d.symbol or "") or d.position_id<=0))
    for pos in ids:
        if verify(api,login)!=identity: raise ValueError("identity_changed")
        full=api.history_deals_get(position=pos)
        if full is None or verify(api,login)!=identity: raise ValueError("history_unavailable")
        if pos in active_ids:
            excluded["open_at_capture"]+=1;continue
        try:
            if not {d.ticket for d in allrows if d.position_id==pos}.issubset({d.ticket for d in full}):
                raise ValueError("range_history_mismatch")
            r=reconcile(full,pos,shift)
        except (ValueError,InvalidOperation,AttributeError,TypeError,OverflowError):
            excluded["incomplete_or_mixed"]+=1;continue
        if start<=r["closed"]<end: closed.append(r)
        else: excluded["outside_close_period"]+=1
    if verify(api,login)!=identity: raise ValueError("identity_changed")
    closed.sort(key=lambda x:x["closed"])
    # Only attributed charges attached to deals; cannot infer broker costs not present in history.
    body={"schema":SCHEMA,"server":SERVER,"mode":"demo","currency":"BRL","magic":MAGIC,
          "start":start,"end":end,"captured":now,"clock_shift_seconds":shift,
          "trades":closed,"excluded":dict(excluded),"unattributed_magic_deals":unattributed}
    return dict(body,sha256=canonical(body))


def metrics(trades):
    vals=[dec(r["net"]) for r in trades]
    profit=sum((x for x in vals if x>0),Decimal(0))
    loss=-sum((x for x in vals if x<0),Decimal(0))
    equity=Decimal(0); peak=Decimal(0); dd=Decimal(0); curve=[]; wins=losses=zeros=0
    days=defaultdict(lambda:{"net":Decimal(0),"trades":0}); timestamps=defaultdict(Decimal)
    for row,v in zip(trades,vals):
        timestamps[row["closed"]]+=v
        wins+=v>0;losses+=v<0;zeros+=v==0
        day=datetime.fromtimestamp(row["closed"],SP).date().isoformat()
        days[day]["net"]+=v;days[day]["trades"]+=1
    for stamp,v in sorted(timestamps.items()):
        equity+=v;peak=max(peak,equity);dd=max(dd,peak-equity)
        curve.append({"time":stamp,"net":float(equity)})
    return {"net":float(equity),"trades":len(vals),"wins":wins,"losses":losses,"zeros":zeros,
            "win_rate":wins/len(vals) if vals else None,"profit_factor":float(profit/loss) if loss else None,
            "payoff":float((profit/wins)/(loss/losses)) if wins and losses else None,
            "drawdown_closed":float(dd),"positive_net":float(profit),"negative_net":float(loss),
            "curve":curve,"days":[{"date":d,"net":float(v["net"]),"trades":v["trades"]} for d,v in sorted(days.items())]}


def read_performance(path):
    if path is None: return None
    try:
        with Path(path).open("rb") as f:
            raw=f.read(8*1024*1024+1)
        if len(raw)>8*1024*1024: raise ValueError("limit")
        s=json.loads(raw)
        h=s.pop("sha256",None)
        if (canonical(s)!=h or s["schema"]!=SCHEMA or s["server"]!=SERVER or s["mode"]!="demo"
            or s["currency"]!="BRL" or s["magic"]!=MAGIC or len(s["trades"])>MAX_POSITIONS):
            raise ValueError("source")
        start,end,captured=(s[k] for k in ("start","end","captured"))
        if not all(type(x) in (int,float) and math.isfinite(x) for x in (start,end,captured)) or not start<end<=captured<=time.time()+2:
            raise ValueError("time")
        trades=s["trades"]
        prior=0
        for r in trades:
            if (not ALLOWED.fullmatch(r["symbol"]) or r["side"] not in ("buy","sell")
                or not start<=r["closed"]<end or not 0<r["opened"]<=r["closed"] or r["closed"]<prior
                or type(r["volume"]) is not int or r["volume"]<=0 or type(r["deals"]) is not int or r["deals"]<2
                or abs(dec(r["gross"])+dec(r["charges"])-dec(r["net"]))>Decimal(".01")
                or dec(r["entry"])<=0 or dec(r["exit"])<=0):
                raise ValueError("trade")
            prior=r["closed"]
        excluded=s["excluded"]
        if not isinstance(excluded,dict) or any(k not in ("open_at_capture","incomplete_or_mixed","outside_close_period") or type(v) is not int or v<0 for k,v in excluded.items()):
            raise ValueError("excluded")
        if type(s["unattributed_magic_deals"]) is not int or s["unattributed_magic_deals"]<0:
            raise ValueError("unattributed")
        groups={a:metrics([r for r in trades if r["symbol"].startswith(a)]) for a in ("WIN","WDO") if any(r["symbol"].startswith(a) for r in trades)}
        return {"status":"captured","start":start,"end":end,"captured":captured,"magic":MAGIC,
                "excluded":excluded,"unattributed":s["unattributed_magic_deals"],
                "metrics":metrics(trades),"groups":groups,"recent":[{k:r[k] for k in ("symbol","side","volume","opened","closed","gross","charges","net","entry","exit","deals")} for r in trades[-250:]]}
    except (OSError,ValueError,TypeError,KeyError,AttributeError,OverflowError,InvalidOperation):
        return {"status":"invalid"}


def write_new_snapshot(path, snapshot):
    path=Path(path)
    # New output only, not a replacement of native journal, CSV, model or previous snapshot.
    if path.suffix!=".json" or not path.name.startswith("qfi-demo-") or path.exists():
        raise ValueError("new_qfi_snapshot_required")
    with path.open("x",encoding="utf-8") as f:
        json.dump(snapshot,f,ensure_ascii=False,allow_nan=False)
        f.flush();os.fsync(f.fileno())


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--terminal",required=True,type=Path)
    p.add_argument("--start",required=True,help="YYYY-MM-DD (Brasília, inclusive)")
    p.add_argument("--end",required=True,help="YYYY-MM-DD (Brasília, exclusive)")
    p.add_argument("--clock-shift-seconds",required=True,type=int,choices=[0,10800],help="independently verified DEAL timestamp offset, not tick assumption")
    p.add_argument("--output",required=True,type=Path)
    a=p.parse_args()
    if a.terminal.name.lower()!="terminal64.exe" or not a.terminal.is_file(): p.error("terminal explicit required")
    login=int(os.environ["QFI_DEMO_LOGIN"])
    start=datetime.strptime(a.start,"%Y-%m-%d").replace(tzinfo=SP).timestamp()
    end=datetime.strptime(a.end,"%Y-%m-%d").replace(tzinfo=SP).timestamp()
    import MetaTrader5 as mt5
    if not mt5.initialize(str(a.terminal),timeout=10000): raise SystemExit("MT5 initialization failed")
    try:
        result=collect(mt5,login,start,end,a.clock_shift_seconds)
        write_new_snapshot(a.output,result)
        print("Snapshot Demo gravado. Nenhuma ordem enviada.")
    finally: mt5.shutdown()


if __name__=="__main__": main()
