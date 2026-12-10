"""Offline normalized trade replay into the observation-only archive.

This adapter exercises the observer lifecycle without a live login. Its
reports are explicitly tagged as local replay, never independent evidence.
Input is one explicit contract/session in JSON Lines, already normalized
to integer price ticks. No source license or completeness is inferred.
"""
import json
from datetime import datetime
from pathlib import Path
from .ingestion_rules import file_sha256
from .session_observer import SessionObserver,TradeEvent
from .observer_archive import ObserverArchive

def replay_to_archive(path, archive_path, *, symbol, session_date, response_settings=None):
    path=Path(path)
    archive_path=Path(archive_path)
    if path.resolve()==archive_path.resolve():raise ValueError("Archive cannot be source")
    digest=file_sha256(path)
    observer=SessionObserver(symbol=symbol,session_date=session_date,response_settings=response_settings)
    # Local lifecycle emulation only: no actual login, feed or license checked.
    observer.connection(login=True,market=True,license_valid=True)
    required={"symbol","trade_id","timestamp","price_ticks","quantity","side"}
    with path.open(encoding="utf-8") as f:
        for line_no,line in enumerate(f,1):
            row=json.loads(line)
            if not isinstance(row,dict) or set(row)!=required:raise ValueError(f"Invalid event fields on line {line_no}")
            stamp=datetime.fromisoformat(row["timestamp"])
            event=TradeEvent(row["symbol"],row["trade_id"],stamp,row["price_ticks"],row["quantity"],row["side"])
            if not observer.publish(event) or observer.drain(1)!=1:
                break
    if file_sha256(path)!=digest:raise ValueError("Source changed during replay")
    report=observer.finish()
    report["source_kind"]="local_normalized_replay"
    report["source_sha256"]=digest
    report["live_connection_verified"]=False
    report["source_license_verified"]=False
    archive=ObserverArchive(archive_path)
    try:
        saved=archive.append(report)
        inventory=archive.inventory()
    finally:
        archive.close()
    return dict(report=report,saved=saved,inventory=inventory)
