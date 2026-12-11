"""Descriptive settlement curve for one family and reference date."""
from decimal import Decimal
from fractions import Fraction
from itertools import islice
import re

def settlement_curve(records, *, family):
    if family not in ("WIN","WDO"):
        raise ValueError("Invalid family")
    rows=tuple(islice(records,101))
    if not 1<=len(rows)<=100:
        raise ValueError("Invalid curve size")
    day=rows[0]["report_date"]
    symbols=set()
    ids=set()
    expiries=set()
    for r in rows:
        p=r["settlement"]
        if (r["report_date"]!=day or not re.fullmatch(family+r"[FGHJKMNQUVXZ][0-9]{2}",r["symbol"])
            or r["expiry"]<day or not isinstance(p,Decimal) or not p.is_finite() or p<=0
            or r["symbol"] in symbols or r["security_id"] in ids or r["expiry"] in expiries):
            raise ValueError("Inconsistent curve")
        symbols.add(r["symbol"])
        ids.add(r["security_id"])
        expiries.add(r["expiry"])
    ordered=sorted(rows,key=lambda r:r["expiry"])
    base=Fraction(ordered[0]["settlement"])
    points=tuple(dict(symbol=r["symbol"],expiry=r["expiry"],settlement=r["settlement"],
                      days_to_expiry=(r["expiry"]-day).days,
                      relative_to_front=Fraction(r["settlement"])/base-1) for r in ordered)
    return dict(report_date=day,family=family,points=points,mode="PAPER_ONLY",
                publication_time_verified=False,training_approved=False,forecast=False)
