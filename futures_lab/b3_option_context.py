"""Preserve reported option reference fields without inferring units or underlying."""
import csv
from datetime import date
from decimal import Decimal

def read_option_context(stream, *, family="WDO"):
    if family!="WDO":
        raise ValueError("Only WDO schema inspected")
    reader=csv.DictReader(stream,delimiter=";")
    required=set("RptDt TckrSymb SctyId Asst OptnTp XprtnDt UndrlygInstrm ExrcPric RefPric VoltlyVal DltaVal DataSts".split())
    if not required.issubset(reader.fieldnames or ()) or len(set(reader.fieldnames))!=len(reader.fieldnames):
        raise ValueError("Invalid option schema")
    records={}
    for i,r in enumerate(reader):
        if i>=1000000 or None in r or any(v is None for v in r.values()):
            raise ValueError("Invalid row")
        if r["Asst"]!=family:
            continue
        day=date.fromisoformat(r["RptDt"])
        expiry=date.fromisoformat(r["XprtnDt"])
        sid=int(r["SctyId"])
        strike,price,vol,delta=(Decimal(r[k]) if r[k] else None for k in ("ExrcPric","RefPric","VoltlyVal","DltaVal"))
        if (sid<=0 or expiry<day or r["OptnTp"] not in ("Call","Put") or not r["TckrSymb"]
            or any(v is not None and not v.is_finite() for v in (strike,price,vol,delta))
            or strike is None or strike<=0 or any(v is not None and v<0 for v in (price,vol))):
            raise ValueError("Invalid option")
        record=dict(report_date=day,expiry=expiry,symbol=r["TckrSymb"],security_id=sid,
                    option_type=r["OptnTp"],underlying=r["UndrlygInstrm"] or None,
                    strike=strike,reference_price=price,reported_volatility=vol,reported_delta=delta,status=r["DataSts"])
        key=(day,sid)
        if key in records and records[key]!=record:
            raise ValueError("Conflicting option revisions")
        records[key]=record
    rows=tuple(records.values())
    return dict(records=rows,missing_underlying=sum(r["underlying"] is None for r in rows),
                volatility_units_verified=False,underlying_mapping_verified=False,
                publication_time_verified=False,training_approved=False,mode="PAPER_ONLY")
