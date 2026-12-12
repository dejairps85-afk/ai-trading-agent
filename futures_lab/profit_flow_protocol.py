"""Freeze a prospective flow-study protocol before collecting outcomes.

Calendar dates are caller-declared, not a B3 calendar or a data manifest.
No training, data access, execution, or inference of independent samples.
"""
from datetime import date
import hashlib
import json


def _digest(payload):
    return hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":"),
                                     ensure_ascii=True).encode("utf-8")).hexdigest()


def freeze_flow_protocol(*, inspected_through, sessions, minimum_sessions=30):
    """Register only prospective dates; all previously inspected dates excluded.

    Thirty is a planning floor, not a statistical power guarantee. Missing
    sessions are recorded later, never silently replaced or dropped.
    """
    if type(inspected_through) is not date:
        raise ValueError("explicit inspected-through date required")
    if type(minimum_sessions) is not int or minimum_sessions < 30:
        raise ValueError("planning floor is 30 sessions")
    sessions = tuple(sessions)
    if (len(sessions) < minimum_sessions or any(type(d) is not date for d in sessions)
            or tuple(sorted(set(sessions))) != sessions
            or sessions[0] <= inspected_through):
        raise ValueError("unique chronological prospective dates required")
    record = {
        "schema": "profit-flow-prospective-v1",
        "inspected_through": inspected_through.isoformat(),
        "sessions": [d.isoformat() for d in sessions],
        "minimum_sessions": minimum_sessions,
        "pairs": ["IND/WIN", "DOL/WDO"],
        "bucket_seconds": [5, 10, 30], "primary_bucket_seconds": 10,
        "latency_seconds": [1, 2, 5], "primary_latency_seconds": 1,
        "horizons_seconds": [5, 10, 30, 60], "primary_horizon_seconds": 10,
        "mini_imbalance_threshold": "0.20", "full_confirmation": "same_nonzero_sign",
        "full_large_lots": [50, 100], "mini_large_lots": [250],
        "endpoint_price": "Buyer/Seller quantity-weighted price in exact one-second interval",
        "primary_contrast": "confirmed_minus_unconfirmed_equal_paired_session_weight",
        "missing_policy": "retain_registered_dates_and_missing_endpoints_no_imputation",
        "independence_verified": False, "training_approved": False,
        "promotion_approved": False, "order_permission": False,
    }
    return {**record, "protocol_sha256": _digest(record)}


def audit_registered_coverage(protocol, available_sessions):
    """Inventory date coverage only; never certify provenance or session completeness."""
    payload = dict(protocol)
    supplied = payload.pop("protocol_sha256", None)
    if supplied != _digest(payload):
        raise ValueError("protocol hash mismatch")
    # Rebuild to reject altered settings even if a new hash was computed.
    cutoff = date.fromisoformat(payload["inspected_through"])
    planned = tuple(date.fromisoformat(s) for s in payload["sessions"])
    if freeze_flow_protocol(inspected_through=cutoff, sessions=planned,
                            minimum_sessions=payload["minimum_sessions"]) != protocol:
        raise ValueError("protocol settings mismatch")
    actual = tuple(available_sessions)
    if (any(type(d) is not date for d in actual)
            or len(actual) != len(set(actual))):
        raise ValueError("unique explicit inventory dates required")
    observed = set(actual)
    expected = set(planned)
    return {
        "protocol_sha256": supplied,
        "registered_sessions": len(planned),
        "available_registered_dates": [d.isoformat() for d in planned if d in observed],
        "missing_registered_dates": [d.isoformat() for d in planned if d not in observed],
        "unregistered_dates": [d.isoformat() for d in sorted(observed-expected)],
        "all_registered_dates_present": expected <= observed,
        "complete_session_verified": False, "independence_verified": False,
        "training_approved": False, "promotion_approved": False,
        "order_permission": False,
    }
