"""Integrate frozen session evidence with the research-only selective gate.

One frozen specification at a time; do not choose configurations on the
validation sessions. Metadata verification is external, not inferred here.
"""
from datetime import date
from hashlib import sha256
import json
from .session_pattern_evidence import summarize_pattern
from .selective_pattern_gate import review

def specification_id(spec):
    required={"symbol","observation_ms","horizon_ms","latency_ms","flow_min","large_level","patterns","discovery_dates"}
    if set(spec)!=required:raise ValueError("Incomplete frozen specification")
    # Current outcome implementation is WIN-specific (one BRL per tick).
    import re
    if not isinstance(spec["symbol"],str) or not re.fullmatch(r"WIN[FGHJKMNQUVXZ][0-9]{2}",spec["symbol"]):raise ValueError("Explicit WIN contract required")
    for k in ("observation_ms","horizon_ms","latency_ms","flow_min","large_level"):
        if type(spec[k]) is not int or spec[k]<=0:raise ValueError("Invalid frozen parameter")
    days=spec["discovery_dates"]
    if not isinstance(days,list) or not days or len(set(days))!=len(days) or any(date.fromisoformat(d).isoformat()!=d for d in days):raise ValueError("Invalid discovery dates")
    keys=[]
    for p in spec["patterns"]:
        if not isinstance(p,list) or len(p)!=3 or p[0] not in ("weak_flow","followed_flow","opposed_flow","stalled_flow") or type(p[1]) is not int or p[1] not in (-1,0,1) or p[2] not in ("bid","ask","both","neither"):raise ValueError("Invalid frozen pattern")
        if (p[0]=="weak_flow")!=(p[1]==0):raise ValueError("Inconsistent pattern")
        keys.append(tuple(p))
    if not keys or len(keys)!=len(set(keys)):raise ValueError("Empty or duplicate patterns")
    return sha256(json.dumps(spec,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()

def audit(spec, sessions, *, frozen_id, validation_verified=False):
    digest=specification_id(spec)
    if digest!=frozen_id:raise ValueError("Frozen specification changed")
    sessions=list(sessions)
    for s in sessions:
        if s.get("specification_id")!=digest or s.get("symbol")!=spec["symbol"]:raise ValueError("Mismatched validation specification or contract")
        if date.fromisoformat(s["date"])<=max(date.fromisoformat(d) for d in spec["discovery_dates"]):raise ValueError("Validation not strictly subsequent to discovery")
    records=[]
    for p in spec["patterns"]:
        evidence=summarize_pattern(sessions,pattern=p,discovery_dates=spec["discovery_dates"],hypotheses=2*len(spec["patterns"]))
        decision=review(evidence,independent_sessions=evidence["independent_sessions"],independent_validation=validation_verified)
        records.append(dict(evidence=evidence,decision=decision))
    return dict(specification_id=digest,reviewed_sessions=len(sessions),patterns=len(records),
                eligible_for_research_review=sum(not r["decision"]["observe_only"] for r in records),
                observe_only=sum(r["decision"]["observe_only"] for r in records),records=records,
                order_permission=False,training_approved=False,live_approved=False,mode="PAPER_ONLY")
