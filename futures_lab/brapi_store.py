"""Append-only local research snapshots. Never silently overwrite revisions."""
import json
from pathlib import Path
from decimal import Decimal
from datetime import date
from hashlib import sha256
from .brapi_history import history_url

def save_snapshot(directory, snapshot):
    report=snapshot["report"]
    symbol=report["symbol"]
    history_url(symbol)
    if snapshot.get("training_approved") is not False or report.get("training_approved") is not False:
        raise ValueError("Research-only snapshot required")
    def encode(value):
        if isinstance(value,Decimal):
            return str(value)
        if isinstance(value,date):
            return value.isoformat()
        raise TypeError("Unsupported snapshot value")
    data=json.dumps(snapshot,default=encode,sort_keys=True,allow_nan=False,separators=(",",":")).encode("utf-8")
    if len(data)>4*1024*1024:
        raise ValueError("Snapshot exceeds capacity")
    digest=sha256(data).hexdigest()
    root=Path(directory)
    root.mkdir(parents=True,exist_ok=True)
    path=root/(symbol+"-"+digest+".json")
    try:
        with path.open("xb") as stream:
            stream.write(data)
    except FileExistsError:
        if path.read_bytes()!=data:
            raise ValueError("Snapshot integrity conflict")
    return dict(path=str(path),sha256=digest,mode="PAPER_ONLY",training_approved=False)
