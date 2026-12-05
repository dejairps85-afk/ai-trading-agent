"""Deterministic research identity; not proof of source authenticity."""
import hashlib
import json
import re
from decimal import Decimal


def research_identity(*, symbol, model_sha256, capture_sha256,
                      template_sha256, feature_sha256, execution):
    if not isinstance(symbol,str) or not re.fullmatch(
            r"(WIN[GJMQVZ]|WDO[FGHJKMNQUVXZ])[0-9]{2}",symbol):
        raise ValueError("Explicit contract required")
    digests=(model_sha256,capture_sha256,template_sha256,feature_sha256)
    if any(not isinstance(v,str) or not re.fullmatch(r"[0-9a-f]{64}",v)
           for v in digests):
        raise ValueError("Invalid artifact digest")
    required={"holding_ns","latency_ns","timeout_ns","quantity",
              "tick_value","fee_per_side","slippage_ticks","max_position_loss"}
    if not isinstance(execution,dict) or set(execution)!=required:
        raise ValueError("Incomplete execution policy")
    normalized={}
    for key in ("holding_ns","latency_ns","timeout_ns","quantity","slippage_ticks"):
        v=execution[key]
        if type(v) is not int or v<0 or (key in ("holding_ns","quantity") and v==0):
            raise ValueError("Invalid execution integer")
        normalized[key]=v
    for key in ("tick_value","fee_per_side","max_position_loss"):
        v=execution[key]
        if key=="max_position_loss" and v is None:
            normalized[key]=None
            continue
        if not isinstance(v,Decimal) or not v.is_finite() or v<0 or (key!="fee_per_side" and v==0):
            raise ValueError("Invalid execution decimal")
        normalized[key]=format(v,"f").rstrip("0").rstrip(".") if "." in format(v,"f") else format(v,"f")
        if v==0:
            normalized[key]="0"
    payload=["research_identity_v1",symbol,*digests,normalized]
    return hashlib.sha256(json.dumps(payload,sort_keys=True,separators=(",",":")).encode()).hexdigest()
