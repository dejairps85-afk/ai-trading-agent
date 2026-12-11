"""Synthetic Profit pair adapter: causal flow snapshots, not orders or fills."""
from datetime import timedelta
from decimal import Decimal

from .profit_flow_pair import analyze_synthetic_pair


def _features(bucket):
    if bucket is None:
        return None
    volume = bucket["volume"]
    signed = volume["Buyer"] + volume["Seller"]
    delta = volume["Buyer"] - volume["Seller"]
    return {
        "buyer_volume": volume["Buyer"], "seller_volume": volume["Seller"],
        "rlp_volume": volume["RLP"], "auction_volume": volume["Auction"],
        "cross_trade_volume": volume["Cross Trade"], "delta": delta,
        "imbalance": Decimal(delta) / signed if signed else None,
        "persistence": bucket["persistence"],
        "large_count": bucket["large_count"],
        "large_volume": bucket["large_volume"],
    }


def _decision_rows(pair, *, latency_seconds, mini_threshold):
    """Transform analyzer output; never use prices or invent missing bins."""
    if (pair.get("synthetic") is not True or any(pair.get(k) is not False for k in
            ("training_approved", "live_approved", "order_permission"))):
        raise ValueError("only synthetic unapproved pair artifacts")
    if type(latency_seconds) is not int or latency_seconds < 1:
        raise ValueError("at least one second of hypothetical latency required")
    if (not isinstance(mini_threshold, Decimal) or not mini_threshold.is_finite()
            or not 0 < mini_threshold <= 1):
        raise ValueError("finite Decimal threshold in (0,1] required")
    rows = []
    for b in pair["rows"]:
        full, mini = _features(b["full"]), _features(b["mini"])
        x = full["imbalance"] if full else None
        y = mini["imbalance"] if mini else None
        mini_signal = (1 if y >= mini_threshold else -1 if y <= -mini_threshold else 0) if y is not None else 0
        if not mini_signal:
            paired_signal = 0
            reason = "missing_mini_signed_flow" if y is None else "mini_below_threshold"
        elif x is None:
            paired_signal, reason = 0, "missing_full_signed_flow"
        elif x * mini_signal <= 0:
            paired_signal, reason = 0, "full_not_confirming"
        else:
            paired_signal, reason = mini_signal, "same_direction"
        rows.append({
            "start_local": b["start_local"],
            "bucket_closed_local": b["available_from_local"],
            "decision_not_before_local": b["available_from_local"] + timedelta(seconds=latency_seconds),
            "full": full, "mini": mini,
            "mini_only_direction": mini_signal,
            "full_confirmed_direction": paired_signal,
            "reason": reason,
            "imbalance_difference": x-y if x is not None and y is not None else None,
            "direction_conflict": x*y < 0 if x is not None and y is not None else None,
        })
    eligible = sum(r["mini_only_direction"] != 0 for r in rows)
    confirmed = sum(r["full_confirmed_direction"] != 0 for r in rows)
    return {
        "synthetic": True, "full_symbol": pair["full_symbol"],
        "mini_symbol": pair["mini_symbol"], "session_date": pair["session_date"],
        "seconds": pair["seconds"], "latency_seconds": latency_seconds,
        "mini_threshold": mini_threshold, "rows": rows,
        "observed_union_bins": len(rows), "mini_eligible_bins": eligible,
        "full_confirmed_bins": confirmed, "confirmation_coverage":
            Decimal(confirmed)/eligible if eligible else None,
        "complete_session_verified": False, "training_approved": False,
        "promotion_approved": False, "live_approved": False, "order_permission": False,
    }


def build_synthetic_profit_flow(full_dir, mini_dir, *, seconds=10,
                                latency_seconds=1, mini_threshold=Decimal("0.20")):
    """Read verified synthetic Parquet pair via existing Profit analyzer.

    Direction is a research candidate only (1/-1/0); no order, execution,
    training or PnL. Bucket end plus assumed latency is not evidence of
    actual feed availability. Empty wall-clock bins are not imputed.
    """
    pair = analyze_synthetic_pair(full_dir, mini_dir, seconds=seconds)
    return _decision_rows(pair, latency_seconds=latency_seconds, mini_threshold=mini_threshold)
