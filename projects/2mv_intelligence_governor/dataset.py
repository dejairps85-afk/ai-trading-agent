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
    raw_by_session: dict[str, list[dict[str, str]]] = {}
    with open(path, newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        file_missing = FULL_REQUIRED - set(reader.fieldnames or ())
        if file_missing:
            return [SessionCoverage("__file__", 0, 0,
                                    {"missing_columns": len(file_missing)})]
        for raw in reader:
            session = (raw.get("session") or "__missing__").strip() or "__missing__"
            totals[session] += 1
            raw_by_session.setdefault(session, []).append(raw)
    reports: list[SessionCoverage] = []
    for session in sorted(totals):
        rows = raw_by_session[session]
        reasons = counters.setdefault(session, Counter())
        row_reasons = [_row_reasons(raw) for raw in rows]
        parsed_times: list[datetime | None] = []
        for raw in rows:
            try:
                parsed_times.append(datetime.fromisoformat(raw["timestamp"].replace("Z", "+00:00")))
            except (KeyError, ValueError):
                parsed_times.append(None)
        for index in range(1, len(parsed_times)):
            previous, current = parsed_times[index - 1], parsed_times[index]
            if previous is not None and current is not None and current <= previous:
                row_reasons[index].append("non_monotonic_timestamp")
        censored = any((raw.get("session_status") or "").strip().lower() == "censored"
                       for raw in rows)
        if censored:
            reasons["censored_session"] += len(rows)
        for values in row_reasons:
            for reason in sorted(set(values)):
                reasons[reason] += 1
        accepted = 0 if censored else sum(not values for values in row_reasons)
        reports.append(SessionCoverage(session, totals[session], accepted, dict(reasons)))
    return reports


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


def _row_reasons(raw: dict[str, str]) -> list[str]:
    reasons: list[str] = []
    if any(not (raw.get(key) or "").strip() for key in FULL_REQUIRED):
        reasons.append("missing_value")
    try:
        timestamp = datetime.fromisoformat((raw.get("timestamp") or "").replace("Z", "+00:00"))
        if timestamp.tzinfo is None:
            reasons.append("timezone_required")
    except ValueError:
        reasons.append("invalid_timestamp")
    status = (raw.get("session_status") or "").strip().lower()
    if status not in {"complete", "censored"}:
        reasons.append("invalid_session_status")
    if any((raw.get(key) or "").strip().lower() != "independent"
           for key in ("volume_provenance", "aggression_provenance", "spread_provenance")):
        reasons.append("unproven_provenance")
    numbers: dict[str, float] = {}
    for key in ("close", "high", "low", "volume", "aggression", "spread_ticks",
                "pnl_reais", "peak_pnl_reais", "consecutive_losses", "data_age_ms"):
        try:
            numbers[key] = _number(raw, key)
        except DatasetValidationError as exc:
            reasons.append(exc.reason)
    if {"low", "close", "high"} <= numbers.keys() and (
            numbers["high"] < numbers["low"]
            or not numbers["low"] <= numbers["close"] <= numbers["high"]):
        reasons.append("invalid_ohlc")
    if any(numbers.get(key, 0) < 0 for key in ("volume", "spread_ticks", "data_age_ms")):
        reasons.append("negative_value")
    streak = numbers.get("consecutive_losses")
    if streak is not None and (streak < 0 or not streak.is_integer()):
        reasons.append("invalid_streak")
    return sorted(set(reasons))


def load_csv(path: str | Path) -> list[MarketRow]:
    rows: list[MarketRow] = []
    with open(path, newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        missing = FULL_REQUIRED - set(reader.fieldnames or ())
        if missing:
            raise DatasetValidationError("missing_columns", str(sorted(missing)))
        for raw in reader:
            reasons = _row_reasons(raw)
            if reasons:
                raise DatasetValidationError(reasons[0], ",".join(reasons))
            try:
                ts = datetime.fromisoformat(raw["timestamp"].replace("Z", "+00:00"))
            except (TypeError, ValueError) as exc:
                raise DatasetValidationError("invalid_timestamp", raw.get("timestamp", "")) from exc
            if ts.tzinfo is None:
                raise DatasetValidationError("timezone_required", raw["timestamp"])
            session = (raw.get("session") or "").strip()
            status = (raw.get("session_status") or "").strip().lower()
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
