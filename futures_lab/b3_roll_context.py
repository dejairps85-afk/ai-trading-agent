"""Descriptive open-interest migration, not confirmed participant rollover."""
from itertools import islice
from fractions import Fraction
from datetime import date
import re
from .b3_context_csv import OpenPosition

def roll_context(records, *, family, expiries):
    if family not in ("WIN","WDO"):
        raise ValueError("Invalid family")
    rows=tuple(islice(records,101))
    if not 1<=len(rows)<=100:
        raise ValueError("Invalid record count")
    if not all(isinstance(r,OpenPosition) for r in rows):
        raise ValueError("Invalid record type")
    day=rows[0].report_date
    seen=set()
    ids=set()
    dates=set()
    for r in rows:
        expiry=expiries.get(r.symbol)
        if (r.report_date!=day or not re.fullmatch(family+r"[FGHJKMNQUVXZ][0-9]{2}",r.symbol)
            or type(expiry) is not date or expiry<day or expiry in dates
            or r.symbol in seen or r.security_id in ids or type(r.security_id) is not int
            or r.security_id<=0 or type(r.contracts) is not int or type(r.change) is not int
            or r.contracts<0 or r.contracts-r.change<0):
            raise ValueError("Inconsistent position or expiry")
        seen.add(r.symbol)
        ids.add(r.security_id)
        dates.add(expiry)
    ordered=sorted(rows,key=lambda r:expiries[r.symbol])
    front=ordered[0]
    later_growth=sum(max(0,r.change) for r in ordered[1:])
    front_decline=max(0,-front.change)
    total=sum(r.contracts for r in ordered)
    previous=sum(r.contracts-r.change for r in ordered)
    return dict(report_date=day,family=family,front=front.symbol,
                front_decline=front_decline,later_growth=later_growth,
                coincident_change=min(front_decline,later_growth),
                net_change=total-previous,
                front_share=Fraction(front.contracts,total) if total else None,
                previous_front_share=Fraction(front.contracts-front.change,previous) if previous else None,
                observed_contracts=len(rows),rollover_confirmed=False,
                coverage_verified=False,publication_time_verified=False,
                training_approved=False,mode="PAPER_ONLY")
