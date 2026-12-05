"""Offline B3 open-interest CSV reader; publication time is not inferred."""
import csv
import re
from datetime import date
from dataclasses import dataclass

@dataclass(frozen=True)
class OpenPosition:
    report_date: date
    symbol: str
    security_id: int
    contracts: int
    change: int
    status: str

def read_open_positions(stream, *, family):
    if family not in ("WIN","WDO"):
        raise ValueError("Invalid family")
    reader=csv.DictReader(stream,delimiter=";")
    required={"RptDt","TckrSymb","SctyId","OpnIntrst","VartnOpnIntrst","DataSts"}
    if not required.issubset(reader.fieldnames or ()) or len(set(reader.fieldnames))!=len(reader.fieldnames):
        raise ValueError("Invalid open-position schema")
    result={}
    for i,row in enumerate(reader):
        if i>=1000000:
            raise ValueError("Row limit exceeded")
        if None in row or any(v is None for v in row.values()):
            raise ValueError("Malformed CSV row")
        symbol=row["TckrSymb"]
        if not re.fullmatch(family+r"[FGHJKMNQUVXZ][0-9]{2}",symbol):
            continue
        day=date.fromisoformat(row["RptDt"])
        sid=int(row["SctyId"])
        contracts=int(row["OpnIntrst"])
        change=int(row["VartnOpnIntrst"])
        if sid<=0 or contracts<0 or contracts-change<0 or not row["DataSts"]:
            raise ValueError("Invalid open position")
        record=OpenPosition(day,symbol,sid,contracts,change,row["DataSts"])
        key=(day,symbol,sid)
        if key in result and result[key]!=record:
            raise ValueError("Conflicting versions; publication order required")
        result[key]=record
    return dict(records=tuple(result.values()),mode="PAPER_ONLY",
                publication_time_verified=False,training_approved=False)
