"""Offline normalization only; no webhook server, authentication or order execution."""
from dataclasses import dataclass
from datetime import datetime, timezone, timedelta
import re
import json
from hashlib import sha256

@dataclass(frozen=True)
class TechnicalAlert:
    symbol: str
    bar_close: datetime
    received_at: datetime
    direction: int
    interval_minutes: int
    identity: str
    source: str = "tradingview_unverified"
    mode: str = "PAPER_ONLY"
    training_approved: bool = False
    live_approved: bool = False

def parse_alert(payload, *, received_at, max_age):
    if not isinstance(received_at,datetime) or received_at.utcoffset() is None:
        raise ValueError("Aware receipt timestamp required")
    if not isinstance(max_age,timedelta) or not timedelta(0)<max_age<=timedelta(days=1):
        raise ValueError("Invalid freshness limit")
    if not isinstance(payload,dict) or set(payload)!={"symbol","bar_close","direction","interval_minutes","confirmed"}:
        raise ValueError("Unexpected alert fields")
    symbol=payload["symbol"]
    if not isinstance(symbol,str) or not re.fullmatch(r"(WIN|WDO)[FGHJKMNQUVXZ][0-9]{2}",symbol):
        raise ValueError("Explicit contract required")
    direction=payload["direction"]
    interval=payload["interval_minutes"]
    if type(direction) is not int or direction not in (-1,0,1) or type(interval) is not int or interval not in (1,3,5,15,30,60):
        raise ValueError("Invalid signal or interval")
    if payload["confirmed"] is not True:
        raise ValueError("Unconfirmed bar")
    stamp=payload["bar_close"]
    if not isinstance(stamp,str):
        raise ValueError("Invalid bar timestamp")
    close=datetime.fromisoformat(stamp.replace("Z","+00:00"))
    if close.utcoffset() is None:
        raise ValueError("Aware bar timestamp required")
    close=close.astimezone(timezone.utc)
    received_at=received_at.astimezone(timezone.utc)
    if not timedelta(0)<=received_at-close<=max_age:
        raise ValueError("Future or stale alert")
    identity=sha256(json.dumps([symbol,close.isoformat(),interval],separators=(",",":")).encode()).hexdigest()
    return TechnicalAlert(symbol,close,received_at,direction,interval,identity)
