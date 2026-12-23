"""CSV ingestion and causal feature construction for 2MV replay data."""

from __future__ import annotations

import csv
from collections import Counter
from dataclasses import dataclass
from datetime import datetime
import math
from pathlib import Path
from statistics import mean, pstdev
from typing import Iterable

from governor import FeatureVector


FULL_REQUIRED = {
    "timestamp", "session", "session_status", "close", "high", "low",
    "volume", "volume_provenance", "aggression", "aggression_provenance",
    "spread_ticks", "spread_provenance", "pnl_reais", "peak_pnl_reais",
    "consecutive_losses", "data_age_ms",
}


class DatasetValidationError(ValueError):
    def __init__(self, reason: str, detail: str = "") -> None:
        self.reason = reason
        super().__init__(f"{reason}: {detail}" if detail else reason)


@dataclass(frozen=True)
class SessionCoverage:
    session: str
    rows: int
    accepted: int
    abstention_reasons: dict[str, int]


def inspect_csv(path: str | Path) -> list[SessionCoverage]:
    """Reports coverage without turning invalid/reconstructed values into data."""
    counters: dict[str, Counter[str]] = {}
    totals: Counter[str] = Counter()
    accepted: Counter[str] = Counter()
    with open(path, newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        file_missing = FULL_REQUIRED - set(reader.fieldnames or ())
        if file_missing:
            return [SessionCoverage("__file__", 0, 0,
                                    {"missing_columns": len(file_missing)})]
        for raw in reader:
            session = (raw.get("session") or "__missing__").strip() or "__missing__"
            totals[session] += 1
            reasons = counters.setdefault(session, Counter())
            missing = [key for key in FULL_REQUIRED if not (raw.get(key) or "").strip()]
            if missing:
                reasons["missing_value"] += 1
                continue
            if any((raw.get(key) or "").strip().lower() != "independent"
                   for key in ("volume_provenance", "aggression_provenance",
                               "spread_provenance")):
                reasons["unproven_provenance"] += 1
                continue
            if raw["session_status"].strip().lower() == "censored":
                reasons["censored_session"] += 1
                continue
            if raw["session_status"].strip().lower() != "complete":
                reasons["invalid_session_status"] += 1
                continue
            try:
                for key in ("close", "high", "low", "volume", "aggression",
                            "spread_ticks", "pnl_reais", "peak_pnl_reais",
                            "consecutive_losses", "data_age_ms"):
                    _number(raw, key)
            except DatasetValidationError as exc:
                reasons[exc.reason] += 1
                continue
            accepted[session] += 1
    return [SessionCoverage(session, totals[session], accepted[session], dict(counters[session]))
            for session in sorted(totals)]


@dataclass(frozen=True)
class MarketRow:
    timestamp: datetime
    close: float
    high: float
    low: float
    volume: float
    aggression: float
    spread_ticks: float
    pnl_reais: float
    peak_pnl_reais: float
    consecutive_losses: int
    data_age_ms: float
    session: str
    session_status: str


@dataclass(frozen=True)
class Sample:
    timestamp: datetime
    session: str
    features: FeatureVector
    close: float
    forward_close: float | None = None


def _number(raw: dict[str, str], key: str) -> float:
    value = raw.get(key)
    if value is None or not value.strip():
        raise DatasetValidationError("missing_value", key)
    try:
        parsed = float(value)
    except ValueError as exc:
        raise DatasetValidationError("invalid_number", key) from exc
    if not math.isfinite(parsed):
        raise DatasetValidationError("non_finite", key)
    return parsed


def load_csv(path: str | Path) -> list[MarketRow]:
    rows: list[MarketRow] = []
    with open(path, newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        missing = FULL_REQUIRED - set(reader.fieldnames or ())
        if missing:
            raise DatasetValidationError("missing_columns", str(sorted(missing)))
        for raw in reader:
            try:
                ts = datetime.fromisoformat(raw["timestamp"].replace("Z", "+00:00"))
            except (TypeError, ValueError) as exc:
                raise DatasetValidationError("invalid_timestamp", raw.get("timestamp", "")) from exc
            if ts.tzinfo is None:
                raise DatasetValidationError("timezone_required", raw["timestamp"])
            session = (raw.get("session") or "").strip()
            status = (raw.get("session_status") or "").strip().lower()
            if not session:
                raise DatasetValidationError("missing_value", "session")
            if status not in {"complete", "censored"}:
                raise DatasetValidationError("invalid_session_status", status)
            for field in ("volume_provenance", "aggression_provenance", "spread_provenance"):
                if (raw.get(field) or "").strip().lower() != "independent":
                    raise DatasetValidationError("unproven_provenance", field)
            rows.append(MarketRow(
                timestamp=ts,
                close=_number(raw, "close"), high=_number(raw, "high"),
                low=_number(raw, "low"), volume=_number(raw, "volume"),
                aggression=_number(raw, "aggression"),
                spread_ticks=_number(raw, "spread_ticks"),
                pnl_reais=_number(raw, "pnl_reais"),
                peak_pnl_reais=_number(raw, "peak_pnl_reais"),
                consecutive_losses=int(_number(raw, "consecutive_losses")),
                data_age_ms=_number(raw, "data_age_ms"),
                session=session, session_status=status,
            ))
    for row in rows:
        if row.high < row.low or not (row.low <= row.close <= row.high):
            raise DatasetValidationError("invalid_ohlc", row.timestamp.isoformat())
        if row.volume < 0 or row.spread_ticks < 0 or row.data_age_ms < 0:
            raise DatasetValidationError("negative_value", row.timestamp.isoformat())
    if any(b.timestamp <= a.timestamp for a, b in zip(rows, rows[1:])):
        raise DatasetValidationError("non_monotonic_timestamp")
    return rows


def build_samples(rows: Iterable[MarketRow], window: int = 20,
                  forward_horizon: int = 5) -> list[Sample]:
    data = list(rows)
    if window < 5 or forward_horizon < 1:
        raise ValueError("invalid window/horizon")
    output: list[Sample] = []
    sessions: dict[str, list[MarketRow]] = {}
    for row in data:
        sessions.setdefault(row.session, []).append(row)
    for session, session_rows in sessions.items():
      if any(row.session_status != "complete" for row in session_rows):
        continue
      for i in range(window, len(session_rows)):
        current = session_rows[i]
        history = session_rows[i - window:i + 1]
        closes = [row.close for row in history]
        volumes = [row.volume for row in history[:-1]]
        volume_std = pstdev(volumes) or 1.0
        volume_z = (current.volume - mean(volumes)) / volume_std
        aggressions = [abs(row.aggression) for row in history[:-1]]
        aggression_std = pstdev(aggressions) or 1.0
        aggression_z = (abs(current.aggression) - mean(aggressions)) / aggression_std
        diffs = [b - a for a, b in zip(closes, closes[1:])]
        path = sum(abs(value) for value in diffs)
        efficiency = abs(closes[-1] - closes[0]) / path if path else 0.0
        realized = math.sqrt(sum(value * value for value in diffs) / max(1, len(diffs)))
        true_ranges = [max(row.high - row.low, abs(row.high - previous.close),
                           abs(row.low - previous.close))
                       for previous, row in zip(history, history[1:])]
        atr = mean(true_ranges) if true_ranges else 0.0
        elapsed = max((history[-1].timestamp - history[0].timestamp).total_seconds() / 60, 1e-9)
        speed = abs(closes[-1] - closes[0]) / elapsed
        minute = current.timestamp.hour * 60 + current.timestamp.minute
        vector = FeatureVector(volume_z, aggression_z, current.spread_ticks, atr,
                               realized, efficiency, speed, minute,
                               current.pnl_reais, current.peak_pnl_reais,
                               current.consecutive_losses, current.data_age_ms)
        forward = (session_rows[i + forward_horizon].close
                   if i + forward_horizon < len(session_rows) else None)
        output.append(Sample(current.timestamp, current.session, vector,
                             current.close, forward))
    return output
