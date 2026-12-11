"""Streaming audit for independent trade-tick CSV exports, not a book replay.

Mapping must come from the actual export. All trades retain their original
identity; timestamps alone are not unique. No provenance inferred from CSV.
"""
import csv
import re
from collections import Counter
from datetime import datetime, date
from decimal import Decimal, InvalidOperation
from zoneinfo import ZoneInfo
from .ingestion_rules import file_sha256

def audit(path, *, columns, symbol, session_date, tick_size, side_map,
          timestamp_format, delimiter=";", decimal=",", encoding="utf-8-sig",
          timezone="America/Sao_Paulo", on_trade=None):
    if not re.fullmatch(r"(WIN|WDO|IND|DOL)[FGHJKMNQUVXZ][0-9]{2}",symbol):
        raise ValueError("Explicit contract required")
    day=date.fromisoformat(session_date)
    required={"timestamp","symbol","trade_id","price","quantity","aggressor"}
    if set(columns)!=required or len(set(columns.values()))!=len(required):
        raise ValueError("Explicit distinct column mapping required")
    if not side_map or not set(side_map.values())<= {"buy","sell","unknown"}:
        raise ValueError("Invalid aggression mapping")
    if len(delimiter)!=1 or len(decimal)!=1 or delimiter==decimal:
        raise ValueError("Invalid CSV settings")
    if not isinstance(tick_size,Decimal) or not tick_size.is_finite() or tick_size<=0:
        raise ValueError("Exact tick size required")
    zone=ZoneInfo(timezone)
    seen=set()
    counts=Counter()
    quantities=Counter()
    large=Counter()
    previous=None
    first=None
    rows=0
    errors=Counter()
    def number(raw):
        n=Decimal(raw.strip().replace(decimal,"."))
        if not n.is_finite() or n<=0:raise ValueError("Invalid positive number")
        return n
    with open(path,encoding=encoding,newline="") as f:
        reader=csv.DictReader(f,delimiter=delimiter,strict=True)
        fields=reader.fieldnames or []
        if len(set(fields))!=len(fields) or not set(columns.values())<=set(fields):
            raise ValueError("Missing or duplicate headers")
        for row in reader:
            rows+=1
            try:
                if None in row or any(row.get(v) is None for v in columns.values()):
                    raise ValueError("Malformed row")
                raw={k:row[v].strip() for k,v in columns.items()}
                if raw["symbol"]!=symbol:raise ValueError("Contract mismatch")
                stamp=datetime.strptime(raw["timestamp"],timestamp_format)
                if stamp.tzinfo is None:stamp=stamp.replace(tzinfo=zone)
                stamp=stamp.astimezone(zone)
                if stamp.date()!=day:raise ValueError("Session date mismatch")
                if previous is not None and stamp<previous:raise ValueError("Time regression")
                ident=raw["trade_id"]
                if not ident or ident in seen:raise ValueError("Missing or duplicate trade ID")
                price=number(raw["price"])
                pn,pd=price.as_integer_ratio()
                tn,td=tick_size.as_integer_ratio()
                if (pn*td)%(pd*tn):raise ValueError("Off-grid price")
                q=number(raw["quantity"])
                if q!=q.to_integral_value():raise ValueError("Fractional contracts")
                qty=int(q)
                if raw["aggressor"] not in side_map:raise ValueError("Unknown aggressor code")
                side=side_map[raw["aggressor"]]
                seen.add(ident)
                counts[side]+=1
                quantities[side]+=qty
                for threshold in (50,100,250,500,1000):
                    if qty>=threshold:large[str(threshold)+":"+side]+=1
                if on_trade is not None:on_trade(stamp,(pn*td)//(pd*tn),qty,side)
                if first is None:first=stamp
                previous=stamp
            except (ValueError,InvalidOperation,OverflowError) as exc:
                errors[str(exc)]+=1
    return dict(symbol=symbol,session_date=session_date,sha256=file_sha256(path),
                rows=rows,accepted_rows=sum(counts.values()),trade_counts=dict(counts),
                trade_quantities=dict(quantities),large_trade_counts=dict(large),
                first_timestamp=first.isoformat() if first else None,
                last_timestamp=previous.isoformat() if previous else None,
                errors=dict(errors),structurally_valid=rows>0 and not errors,
                data_kind="trade_ticks",provenance_verified=False,
                book_sequence_verified=False,snapshot_reconciled=False,
                training_approved=False,live_approved=False,mode="PAPER_ONLY")
