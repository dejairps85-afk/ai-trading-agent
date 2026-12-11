"""Prospective paired-flow research, equal weight per session.

Fixed hypotheses: mini buy/sell alone versus same-side confirmation by full.
Missing/ambiguous outcomes remain in denominators. Descriptive only; neither
independence nor executable returns are established by archive validation.
"""
from datetime import date
from collections import Counter
from .profitdll_history_catalog import catalog
from .profitdll_history_archive import study_archives,LIMIT

FIRST_PROSPECTIVE="2026-12-11"
FLOWS={"buy","sell","uncertain","unobserved"}
OUTCOMES={"up","down","flat","uncertain","unobserved"}

def summarize(reports):
    daily={root:{side:[] for side in ("buy","sell")} for root in ("WIN","WDO")}
    used=set();digests=set()
    for r in reports:
        d=r["session_date"];root=r["mini_symbol"][:3]
        if root not in daily or date.fromisoformat(d).isoformat()!=d or d<FIRST_PROSPECTIVE or (root,d) in used:raise ValueError("Nonprospective or repeated session")
        full=("IND" if root=="WIN" else "DOL")+r["mini_symbol"][3:]
        if r["full_symbol"]!=full or r["structurally_valid"] is not True:raise ValueError("Invalid pair")
        if tuple(r[k] for k in ("observation_seconds","latency_seconds","horizon_seconds","grid_seconds","full_min","mini_min"))!=(5,1,5,15,50,250):raise ValueError("Fixed protocol mismatch")
        a=r["archives"]
        if len(a)!=2 or [x["symbol"] for x in a]!=[full,r["mini_symbol"]] or any(x["session_date"]!=d for x in a):raise ValueError("Archive metadata mismatch")
        for x in a:
            h=x["archive_digest"]
            if h in digests or not isinstance(h,str) or len(h)!=64 or any(c not in "0123456789abcdef" for c in h):raise ValueError("Repeated or invalid archive digest")
            digests.add(h)
        used.add((root,d))
        groups={};total=Counter()
        for g in r["groups"]:
            key=(g["full_flow"],g["mini_flow"])
            if key in groups or not set(key)<=FLOWS:raise ValueError("Invalid flow group")
            v=g["outcomes"]
            if not v or not set(v)<=OUTCOMES or any(type(n) is not int or n<=0 for n in v.values()):raise ValueError("Invalid outcome counts")
            groups[key]=Counter(v);total.update(v)
        if sum(total.values())!=r["counts"].get("scheduled",0) or any(total[k]!=r["counts"].get("outcome_"+k,0) for k in OUTCOMES):raise ValueError("Outcome accounting mismatch")
        for side in ("buy","sell"):
            target="up" if side=="buy" else "down"
            confirmed=groups.get((side,side),Counter())
            other=Counter()
            for (f,m),v in groups.items():
                if m==side and f!=side:other.update(v)
            def metrics(v):
                n=sum(v.values())
                return dict(n=n,certain_direction=v[target],uncertain_or_missing=v["uncertain"]+v["unobserved"],rate=v[target]/n if n else None)
            c,o=metrics(confirmed),metrics(other)
            daily[root][side].append(dict(date=d,confirmed=c,other_mini_flow=o,rate_difference=c["rate"]-o["rate"] if c["rate"] is not None and o["rate"] is not None else None))
    result={}
    for root,sides in daily.items():
        result[root]={}
        for side,rows in sides.items():
            comparable=[r for r in rows if r["rate_difference"] is not None]
            n=len(comparable)
            result[root][side]=dict(days=len(rows),comparable_days=n,confirmed_n=sum(r["confirmed"]["n"] for r in rows),other_n=sum(r["other_mini_flow"]["n"] for r in rows),equal_day_rate_difference=sum(r["rate_difference"] for r in comparable)/n if n else None,positive_days=sum(r["rate_difference"]>0 for r in comparable),daily=sorted(rows,key=lambda r:r["date"]),minimum_descriptive_sample_met=n>=10 and sum(r["confirmed"]["n"] for r in comparable)>=100 and sum(r["other_mini_flow"]["n"] for r in comparable)>=100)
    return dict(protocol="paired_flow_prospective_v1",first_session=FIRST_PROSPECTIVE,reviewed_pairs=len(used),results=result,independent_sessions_verified=False,source_provenance_verified=False,executable_pnl=False,training_approved=False,live_approved=False,order_permission=False,holdout_opened=False)

def run(entries,*,max_events=LIMIT):
    # Reject old/holdout dates before opening anything.
    if not isinstance(entries,list) or any(not isinstance(e,dict) or not isinstance(e.get("session_date"),str) or e["session_date"]<FIRST_PROSPECTIVE for e in entries):raise ValueError("Prospective dates only")
    c=catalog(entries,max_events=max_events)
    if c["rejected"] or c["unpaired"]:raise ValueError("Complete valid pairs required")
    paths={(e["symbol"],e["session_date"]):e["path"] for e in entries}
    reports=[]
    for p in c["pairs"]:
        d=p["session_date"];f=p["full_symbol"];m=p["mini_symbol"]
        r=study_archives(paths[f,d],paths[m,d],full_symbol=f,mini_symbol=m,session_date=d,max_events=max_events)
        if [a["archive_digest"] for a in r["archives"]]!=[p["full_digest"],p["mini_digest"]]:raise ValueError("Archive changed after catalog")
        reports.append(r)
    return summarize(reports)

def main(argv=None):
    import argparse,json
    from pathlib import Path
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("inventory",type=Path)
    a=p.parse_args(argv)
    try:r=run(json.loads(a.inventory.read_text(encoding="utf-8")))
    except (OSError,ValueError,TypeError,KeyError):p.exit(2,"Prospective research inventory rejected.\n")
    print(json.dumps(r,ensure_ascii=False,allow_nan=False,indent=2))
    return 0

if __name__=="__main__":raise SystemExit(main())
