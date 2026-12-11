"""Read one B3 settlement publication, preserving exact decimal prices."""
import csv
import re
from datetime import date
from decimal import Decimal

def read_settlements(stream, *, family):
    if family not in ("WIN","WDO"):
        raise ValueError("Invalid family")
    reader=csv.DictReader(stream,delimiter=";")
    required={"RptDt","TckrSymb","SctyId","XprtnDt","AdjstdQt","PrvsAdjstdQt","DataSts","AdjstdQtStin"}
    if not required.issubset(reader.fieldnames or ()) or len(set(reader.fieldnames))!=len(reader.fieldnames):
        raise ValueError("Invalid settlement schema")
    records={}
    for i,row in enumerate(reader):
        if i>=1000000 or None in row or any(v is None for v in row.values()):
            raise ValueError("Invalid row or capacity")
        symbol=row["TckrSymb"]
        if not re.fullmatch(family+r"[FGHJKMNQUVXZ][0-9]{2}",symbol):
            continue
        day=date.fromisoformat(row["RptDt"])
        expiry=date.fromisoformat(row["XprtnDt"])
        sid=int(row["SctyId"])
        price=Decimal(row["AdjstdQt"])
        previous=Decimal(row["PrvsAdjstdQt"])
        if sid<=0 or expiry<day or any(not p.is_finite() or p<=0 for p in (price,previous)):
            raise ValueError("Invalid settlement")
        record=dict(report_date=day,symbol=symbol,security_id=sid,expiry=expiry,
                    settlement=price,previous=previous,status=row["DataSts"],price_status=row["AdjstdQtStin"])
        key=(day,symbol,sid)
        if key in records and records[key]!=record:
            raise ValueError("Conflicting settlement versions")
        records[key]=record
    return dict(records=tuple(records.values()),mode="PAPER_ONLY",publication_time_verified=False,training_approved=False)
