"""Synthetic-only prior-session regime features, no real data or order API."""
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from statistics import median
from collections.abc import Mapping

from .replay_fill_audit import SPECS


@dataclass(frozen=True)
class SyntheticSession:
    # Ordered, explicitly artificial observations, not intrasecond trades.
    prices: tuple
    buyer_volume: int
    seller_volume: int
    other_volume: int


def detect_synthetic_regimes(symbol, sessions, observations, *, synthetic,
                             baseline_days=10, volatility_ratio=Decimal("1.5"),
                             trend_efficiency=Decimal("0.6"),
                             flow_threshold=Decimal("0.2")):
    """Label each target date using only the preceding declared session.

    High volatility takes precedence over directional efficiency; signed
    flow and relative volume are diagnostic features, not trading signals.
    Range is observed price span, not true range or annualized volatility.
    Warmup and missing observations return unknown, not filled values.
    """
    if synthetic is not True:
        raise ValueError("synthetic fixtures only")
    import re
    if not isinstance(symbol, str) or not re.fullmatch(r"(WIN|WDO)[FGHJKMNQUVXZ][0-9]{2}", symbol):
        raise ValueError("explicit mini contract required")
    if type(baseline_days) is not int or baseline_days < 2:
        raise ValueError("baseline needs at least two sessions")
    for v in (volatility_ratio, trend_efficiency, flow_threshold):
        if not isinstance(v, Decimal) or not v.is_finite():
            raise ValueError("finite Decimal thresholds required")
    if volatility_ratio <= 1 or not 0 < trend_efficiency <= 1 or not 0 < flow_threshold <= 1:
        raise ValueError("invalid thresholds")
    sessions = tuple(sessions)
    if (not sessions or any(type(d) is not date for d in sessions)
            or tuple(sorted(set(sessions))) != sessions):
        raise ValueError("unique chronological dates required")
    if not isinstance(observations, Mapping) or not set(observations) <= set(sessions):
        raise ValueError("unexpected observation date")
    tick = SPECS[symbol[:3]][0]
    features = {}
    for day, obs in observations.items():
        if (not isinstance(obs, SyntheticSession) or not isinstance(obs.prices, tuple)
                or len(obs.prices) < 2):
            raise ValueError("at least two explicit prices required")
        if any(not isinstance(p, Decimal) or not p.is_finite() or p <= 0 or p % tick
               for p in obs.prices):
            raise ValueError("invalid tick price")
        volumes = (obs.buyer_volume, obs.seller_volume, obs.other_volume)
        if any(type(v) is not int or v < 0 for v in volumes):
            raise ValueError("invalid volume")
        path = sum((abs(b-a) for a,b in zip(obs.prices, obs.prices[1:])), Decimal(0))
        displacement = obs.prices[-1]-obs.prices[0]
        signed = obs.buyer_volume + obs.seller_volume
        features[day] = {
            "span_ticks": (max(obs.prices)-min(obs.prices))/tick,
            "displacement_ticks": displacement/tick,
            "efficiency": abs(displacement)/path if path else Decimal(0),
            "volume": sum(volumes),
            "imbalance": Decimal(obs.buyer_volume-obs.seller_volume)/signed if signed else None,
        }
    rows = []
    regimes = {}
    for i, day in enumerate(sessions):
        prev = sessions[i-1] if i else None
        prior = features.get(prev)
        history = [features.get(d) for d in sessions[max(0,i-1-baseline_days):max(0,i-1)]]
        row = {"session": day.isoformat(), "observed_on": prev.isoformat() if prev else None,
               "regime": "unknown", "reason": "warmup_or_missing", "features": prior,
               "relative_range": None, "relative_volume": None, "flow": "unknown"}
        if prior is not None and len(history) == baseline_days and all(h is not None for h in history):
            span = median(h["span_ticks"] for h in history)
            volume = median(Decimal(h["volume"]) for h in history)
            row["relative_volume"] = Decimal(prior["volume"])/volume if volume else None
            imbalance = prior["imbalance"]
            if imbalance is not None:
                row["flow"] = ("buy" if imbalance >= flow_threshold else
                               "sell" if imbalance <= -flow_threshold else "neutral")
            if span > 0:
                ratio = prior["span_ticks"]/span
                row["relative_range"] = ratio
                if ratio >= volatility_ratio:
                    label = "high_volatility"
                elif prior["efficiency"] >= trend_efficiency and prior["displacement_ticks"] != 0:
                    label = "trend_up" if prior["displacement_ticks"] > 0 else "trend_down"
                else:
                    label = "range"
                row.update(regime=label, reason="prior_session_rule")
            else:
                row["reason"] = "zero_baseline_range"
        # A date prior to the very first target is not fabricated.
        if prev is not None:
            regimes[day] = (prev, row["regime"])
        rows.append(row)
    return {"synthetic": True, "symbol": symbol, "rows": rows, "regimes": regimes,
            "regime_provenance_verified": False, "training_approved": False,
            "promotion_approved": False}
