"""Offline source eligibility for licensed historical research.

Explicit evidence is required; a claimed timestamp, filename or CSV header
alone never establishes provenance. No acquisition or order routing.
"""
from datetime import date
import re

def review_source(manifest, *, known_digests=(), development_dates=()):
    reasons=[]
    symbol=manifest.get("symbol","")
    if not isinstance(symbol,str) or not re.fullmatch(r"(WIN|WDO|IND|DOL)[FGHJKMNQUVXZ][0-9]{2}",symbol):
        reasons.append("explicit_contract_required")
    day=manifest.get("session_date")
    try:
        parsed=date.fromisoformat(day)
        if parsed.isoformat()!=day:raise ValueError()
    except (TypeError,ValueError):
        reasons.append("invalid_session_date")
    if day in development_dates:reasons.append("development_session_reused")
    digest=manifest.get("sha256")
    if not isinstance(digest,str) or not re.fullmatch(r"[0-9a-f]{64}",digest):
        reasons.append("invalid_digest")
    elif digest in known_digests:reasons.append("duplicate_source")
    for key in ("usage_authorized","session_verified","contract_verified","schema_verified","timestamp_verified","integrity_verified"):
        if manifest.get(key) is not True:reasons.append(key+"_required")
    kind=manifest.get("data_kind")
    if kind not in ("trade_ticks","top_of_book","market_by_price","market_by_order"):
        reasons.append("unsupported_data_kind")
    base_ok=not reasons
    depth_reasons=[]
    if kind not in ("market_by_price","market_by_order"):depth_reasons.append("full_depth_unavailable")
    if manifest.get("book_sequence_verified") is not True:depth_reasons.append("book_sequence_unverified")
    if manifest.get("snapshot_reconciled") is not True:depth_reasons.append("snapshot_unreconciled")
    flow_reasons=[]
    if manifest.get("aggressor_mapping_verified") is not True:flow_reasons.append("aggressor_mapping_unverified")
    if manifest.get("trade_identity_verified") is not True:flow_reasons.append("trade_identity_unverified")
    return dict(eligible_for_source_review=base_ok,
                eligible_for_trade_flow_review=base_ok and not flow_reasons,
                eligible_for_depth_review=base_ok and not depth_reasons,
                reasons=reasons,depth_reasons=depth_reasons,flow_reasons=flow_reasons,
                training_approved=False,live_approved=False,mode="PAPER_ONLY")
