"""Local audit of historical Nelogica tick exports with separate date/time fields.

The official layout lists fields but actual headers, date conventions and
aggressor codes must be verified from an authorized export. Temporary data
is removed on exit. This never establishes order-book or source provenance.
"""
import csv
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from .trade_tick_csv_audit import audit
from .ingestion_rules import file_sha256

def audit_export(path, *, columns, symbol, session_date, tick_size, side_map,
                 date_format, time_format, delimiter=";", decimal=",",
                 encoding="utf-8-sig", timezone="America/Sao_Paulo", response_settings=None):
    required={"symbol","date","time","trade_id","price","quantity","aggressor"}
    if set(columns)!=required or len(set(columns.values()))!=len(required):
        raise ValueError("Explicit separate date/time mapping required")
    if len(delimiter)!=1 or len(decimal)!=1 or delimiter==decimal:
        raise ValueError("Invalid CSV settings")
    from .trade_response_windows import TradeResponseStudy
    study=TradeResponseStudy(**response_settings) if response_settings is not None else None
    canonical=("symbol","timestamp","trade_id","price","quantity","aggressor")
    path=Path(path)
    original_digest=file_sha256(path)
    with TemporaryDirectory() as d:
        target=Path(d)/"normalized.csv"
        with path.open(encoding=encoding,newline="") as src, target.open("w",encoding="utf-8",newline="") as dst:
            reader=csv.DictReader(src,delimiter=delimiter,strict=True)
            fields=reader.fieldnames or []
            if len(fields)!=len(set(fields)) or not set(columns.values())<=set(fields):
                raise ValueError("Missing or duplicate headers")
            writer=csv.DictWriter(dst,fieldnames=canonical,delimiter=delimiter)
            writer.writeheader()
            for row in reader:
                if None in row or any(row.get(v) is None for v in columns.values()):
                    raise ValueError("Malformed row")
                values={k:row[v].strip() for k,v in columns.items()}
                stamp=datetime.strptime(values.pop("date")+" "+values.pop("time"),date_format+" "+time_format)
                values["timestamp"]=stamp.isoformat(timespec="microseconds")
                writer.writerow(values)
        result=audit(target,columns={k:k for k in canonical},symbol=symbol,
                     session_date=session_date,tick_size=tick_size,side_map=side_map,
                     timestamp_format="%Y-%m-%dT%H:%M:%S.%f",delimiter=delimiter,
                     decimal=decimal,encoding="utf-8",timezone=timezone,on_trade=study.add if study else None)
    if file_sha256(path)!=original_digest:raise ValueError("Source changed during audit")
    result["normalized_sha256"]=result["sha256"]
    result["sha256"]=original_digest
    result["source_layout"]="nelogica_split_date_time_explicit_mapping"
    if study is not None:
        result["trade_response_study"]=study.finish() if result["structurally_valid"] else None
    return result
