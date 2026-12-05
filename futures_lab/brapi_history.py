"""Validate documented BRAPI daily futures responses; not an as-of feed."""
import re
from datetime import datetime, timezone
from decimal import Decimal

def history_url(symbol):
    if not isinstance(symbol,str) or not re.fullmatch(r"(WIN|WDO)[FGHJKMNQUVXZ][0-9]{2}",symbol):
        raise ValueError("Explicit WIN/WDO contract required")
    return "https://brapi.dev/api/v2/futures/historical?symbol="+symbol

def parse_history(payload, *, symbol):
    history_url(symbol)
    future=payload["future"]
    if future["symbol"]!=symbol or future["underlyingAsset"]!=symbol[:3]:
        raise ValueError("Unexpected instrument")
    history=future["history"]
    if not isinstance(history,list) or not 1<=len(history)<=400:
        raise ValueError("Invalid history length")
    rows={}
    for r in history:
        stamp=r["date"]
        if type(stamp) is not int or not 0<stamp<4102444800:
            raise ValueError("Invalid timestamp")
        day=datetime.fromtimestamp(stamp,timezone.utc).date()
        if day in rows or r["open"] is not None:
            raise ValueError("Duplicate date or unexpected opening price")
        prices={}
        for k in ("high","low","close","settlement"):
            v=r[k]
            if type(v) not in (int,float,Decimal):
                raise ValueError("Invalid price type")
            p=Decimal(str(v))
            if not p.is_finite() or p<=0:
                raise ValueError("Invalid price")
            prices[k]=p
        if not prices["low"]<=prices["close"]<=prices["high"]:
            raise ValueError("Inconsistent daily range")
        counts={k:r[k] for k in ("trades","volume")}
        if any(type(v) is not int or v<0 for v in counts.values()):
            raise ValueError("Invalid counts")
        rows[day]=dict(date=day,source_timestamp=stamp,open=None,**prices,**counts)
    return dict(symbol=symbol,records=tuple(rows[d] for d in sorted(rows)),
                source="brapi",mode="PAPER_ONLY",training_approved=False,
                publication_time_verified=False,source_authenticated=False)
