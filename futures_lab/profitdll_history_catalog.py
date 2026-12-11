"""Read-only local catalog of normalized historical archives.

Only explicitly supplied contract/day paths are inspected. Frozen holdout
dates are rejected before opening files. Catalog eligibility is structural,
not proof of source provenance, independence, or training permission.
"""
from datetime import date,time
from pathlib import Path
from zoneinfo import ZoneInfo
import re
from collections import Counter
from .profitdll_history_archive import read_into,LIMIT
from .paired_aggression_csv import FROZEN_HOLDOUT

SYMBOL=re.compile(r"(IND|WIN|DOL|WDO)[FGHJKMNQUVXZ][0-9]{2}")
ZONE=ZoneInfo("America/Sao_Paulo")

def catalog(entries,*,max_events=LIMIT):
    if type(max_events) is not int or not 1<=max_events<=LIMIT:raise ValueError("Invalid event capacity")
    if not isinstance(entries,list) or len(entries)>1000:raise ValueError("Explicit bounded inventory required")
    prepared=[]
    # Preflight all entries before opening any archive.
    for e in entries:
        if not isinstance(e,dict) or set(e)!={"symbol","session_date","path"}:raise ValueError("Invalid inventory entry")
        s=e["symbol"];d=e["session_date"]
        if not isinstance(s,str) or not SYMBOL.fullmatch(s):raise ValueError("Explicit contract required")
        if not isinstance(d,str) or date.fromisoformat(d).isoformat()!=d:raise ValueError("Invalid session date")
        if d in FROZEN_HOLDOUT:raise ValueError("Frozen holdout")
        if not isinstance(e["path"],str) or not e["path"]:raise ValueError("Explicit archive path required")
        prepared.append((s,d,Path(e["path"])))
    keys=Counter((s,d) for s,d,p in prepared)
    paths=Counter(str(p.resolve()) for s,d,p in prepared)
    accepted=[];rejected=[];digests=set();file_ids=set()
    for s,d,p in sorted(prepared,key=lambda x:(x[1],x[0],str(x[2]))):
        base=dict(symbol=s,session_date=d)
        try:
            if keys[s,d]!=1:raise ValueError("duplicate_contract_day")
            if paths[str(p.resolve())]!=1:raise ValueError("duplicate_path")
            if p.suffix.lower()!=".sqlite" or p.is_symlink() or not p.is_file():raise ValueError("missing_or_invalid_archive")
            stat=p.stat();identity=(stat.st_dev,stat.st_ino)
            if identity in file_ids:raise ValueError("duplicate_file_identity")
            seen=set();last=None;first=None
            def validate(e):
                nonlocal last,first
                if e.symbol!=s or type(e.trade_id) is not str or not re.fullmatch(r"0|[1-9][0-9]{0,9}",e.trade_id) or int(e.trade_id)>4294967295 or e.trade_id in seen:raise ValueError("invalid_identity")
                if e.stamp.utcoffset() is None:raise ValueError("missing_timezone")
                stamp=e.stamp.astimezone(ZONE)
                if stamp.date().isoformat()!=d or not time(9,15)<=stamp.time()<=time(16,30) or (last is not None and stamp<last):raise ValueError("invalid_chronology")
                if type(e.price_ticks) is not int or e.price_ticks<=0 or type(e.quantity) is not int or e.quantity<=0:raise ValueError("invalid_trade")
                seen.add(e.trade_id)
                if first is None:first=stamp
                last=stamp
            m=read_into(p,symbol=s,session_date=d,consumer=validate,max_events=max_events)
            if m["archive_digest"] in digests:raise ValueError("duplicate_archive_digest")
            now=p.stat()
            if (stat.st_dev,stat.st_ino,stat.st_size,stat.st_mtime_ns)!=(now.st_dev,now.st_ino,now.st_size,now.st_mtime_ns):raise ValueError("archive_changed")
            file_ids.add(identity);digests.add(m["archive_digest"])
            accepted.append(dict(base,records=m["records"],archive_digest=m["archive_digest"],dll_sha256=m["dll_sha256"],first_timestamp=first.isoformat(),last_timestamp=last.isoformat(),trade_type_counts=m["trade_type_counts"]))
        except Exception:
            # Do not expose local filenames, raw data or vendor exceptions.
            rejected.append(dict(base,reason="archive_rejected"))
    available={(r["symbol"],r["session_date"]):r for r in accepted}
    pairs=[];unpaired=[]
    for r in accepted:
        s=r["symbol"];d=r["session_date"]
        root=s[:3]
        other={"IND":"WIN","WIN":"IND","DOL":"WDO","WDO":"DOL"}[root]+s[3:]
        match=available.get((other,d))
        if match is None:unpaired.append(dict(symbol=s,session_date=d));continue
        if root in ("IND","DOL"):
            pairs.append(dict(full_symbol=s,mini_symbol=other,session_date=d,full_digest=r["archive_digest"],mini_digest=match["archive_digest"],same_dll_hash=r["dll_sha256"]==match["dll_sha256"],structurally_paired=True))
    return dict(archives=accepted,rejected=rejected,pairs=pairs,unpaired=unpaired,archive_count=len(accepted),paired_count=len(pairs),records=sum(r["records"] for r in accepted),holdout_opened=False,independent_sessions_verified=False,source_provenance_verified=False,source_completeness_verified=False,side_source_verified=False,training_approved=False,live_approved=False,order_permission=False)

def main(argv=None):
    import argparse,json
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("inventory",type=Path)
    a=p.parse_args(argv)
    try:r=catalog(json.loads(a.inventory.read_text(encoding="utf-8")))
    except (OSError,ValueError,TypeError):p.exit(2,"Invalid inventory or frozen holdout.\n")
    print(json.dumps(r,ensure_ascii=False,allow_nan=False,indent=2))
    return 0 if not r["rejected"] else 2

if __name__=="__main__":raise SystemExit(main())
