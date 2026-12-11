"""Strict offline CSV intake for paired full/mini aggression research.

Headers and side codes must come from a real export, not guessed. No broker
connection, credentials, data publication or order routing.
"""
import csv,json,re
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from zoneinfo import ZoneInfo
from .ingestion_rules import file_sha256
from .session_observer import TradeEvent
from .paired_aggression_study import PairedAggressionStudy

COMMON={"symbol","trade_id","price","quantity","aggressor"}
REQUIRED={"columns","side_map","delimiter","decimal","encoding","timezone"}
FROZEN_HOLDOUT={"2026-12-04","2026-12-07","2026-12-08","2026-12-09","2026-12-10"}

def events(path,symbol,config):
    if not isinstance(config,dict) or not REQUIRED<=set(config):raise ValueError("Explicit source mapping required")
    cols=config["columns"];sides=config["side_map"]
    if not isinstance(cols,dict) or any(not isinstance(v,str) or not v.strip() for v in cols.values()) or len(set(cols.values()))!=len(cols):raise ValueError("Invalid column mapping")
    combined=set(cols)==COMMON|{"timestamp"}
    split=set(cols)==COMMON|{"date","time"}
    if not combined and not split:raise ValueError("Timestamp or separate date/time required")
    expected=REQUIRED|({"timestamp_format"} if combined else {"date_format","time_format"})
    if set(config)!=expected:raise ValueError("Unexpected mapping keys")
    if not isinstance(sides,dict) or not sides or not set(sides.values())<={"buy","sell","unknown"}:raise ValueError("Explicit aggressor codes required")
    delim=config["delimiter"];decimal=config["decimal"]
    if len(delim)!=1 or decimal not in (",",".") or delim==decimal:raise ValueError("Invalid CSV separators")
    zone=ZoneInfo(config["timezone"])
    tick=Decimal("5") if symbol.startswith(("WIN","IND")) else Decimal("0.5")
    def number(raw):
        # Reject thousands separators, scientific notation and ambiguous values.
        if not re.fullmatch(r"[0-9]+(?:"+re.escape(decimal)+r"[0-9]+)?",raw):raise ValueError("Invalid decimal field")
        n=Decimal(raw.replace(decimal,"."))
        if not n.is_finite() or n<=0:raise ValueError("Expected positive number")
        return n
    with Path(path).open(encoding=config["encoding"],newline="") as f:
        reader=csv.DictReader(f,delimiter=delim,strict=True)
        head=reader.fieldnames or []
        if len(head)!=len(set(head)) or not set(cols.values())<=set(head):raise ValueError("Missing or duplicate headers")
        for row in reader:
            if None in row or any(v is None for v in row.values()):raise ValueError("Malformed CSV row")
            v={k:row[n].strip() for k,n in cols.items()}
            if v["symbol"]!=symbol:raise ValueError("Unexpected contract")
            if v["aggressor"] not in sides:raise ValueError("Unmapped aggressor code")
            if combined:stamp=datetime.strptime(v["timestamp"],config["timestamp_format"])
            else:stamp=datetime.strptime(v["date"]+" "+v["time"],config["date_format"]+" "+config["time_format"])
            if stamp.utcoffset() is None:
                # Ambiguous/nonexistent local times are not silently accepted.
                a=stamp.replace(tzinfo=zone,fold=0);b=stamp.replace(tzinfo=zone,fold=1)
                if a.utcoffset()!=b.utcoffset():raise ValueError("Ambiguous local timestamp")
                stamp=a
            p=number(v["price"]);q=number(v["quantity"])
            pn,pd=p.as_integer_ratio();tn,td=tick.as_integer_ratio()
            if (pn*td)%(pd*tn) or q!=q.to_integral_value():raise ValueError("Off-grid price or fractional contracts")
            yield TradeEvent(symbol,v["trade_id"],stamp,(pn*td)//(pd*tn),int(q),sides[v["aggressor"]])

def study_csv(full_path,mini_path,*,full_symbol,mini_symbol,session_date,full_mapping,mini_mapping,max_events=6000000):
    if session_date in FROZEN_HOLDOUT:raise ValueError("Frozen holdout date")
    full_path=Path(full_path);mini_path=Path(mini_path)
    if full_path.samefile(mini_path):raise ValueError("Separate source files required")
    paths={full_symbol:full_path,mini_symbol:mini_path}
    if len(paths)!=2:raise ValueError("Distinct symbols required")
    hashes={s:file_sha256(p) for s,p in paths.items()}
    engine=PairedAggressionStudy(full_symbol=full_symbol,mini_symbol=mini_symbol,session_date=session_date,max_events=max_events)
    for symbol,mapping in ((full_symbol,full_mapping),(mini_symbol,mini_mapping)):
        for e in events(paths[symbol],symbol,mapping):engine.add(e)
    if any(file_sha256(p)!=hashes[s] for s,p in paths.items()):raise ValueError("Source changed during intake")
    report=engine.finish()
    return dict(report,source_sha256=hashes,source_kind="local_explicit_mapped_csv_pair",source_provenance_verified=False,source_license_verified=False,independent_sessions_verified=False,holdout_opened=False)

def main(argv=None):
    import argparse
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("full_csv",type=Path)
    parser.add_argument("mini_csv",type=Path)
    parser.add_argument("mapping",type=Path)
    parser.add_argument("--full-symbol",required=True)
    parser.add_argument("--mini-symbol",required=True)
    parser.add_argument("--session-date",required=True)
    args=parser.parse_args(argv)
    try:
        cfg=json.loads(args.mapping.read_text(encoding="utf-8"))
        if set(cfg)!={"full","mini"}:raise ValueError("Expected full and mini mappings")
        r=study_csv(args.full_csv,args.mini_csv,full_symbol=args.full_symbol,mini_symbol=args.mini_symbol,session_date=args.session_date,full_mapping=cfg["full"],mini_mapping=cfg["mini"])
        print(json.dumps(r,ensure_ascii=False,allow_nan=False,indent=2))
        return 0 if r["structurally_valid"] else 2
    except (OSError,ValueError,TypeError,KeyError,ArithmeticError,csv.Error) as exc:
        parser.exit(2,"Paired intake rejected: "+str(exc)+"\n")

if __name__=="__main__":raise SystemExit(main())
