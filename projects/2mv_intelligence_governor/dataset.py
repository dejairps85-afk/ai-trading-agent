"""CSV ingestion and causal feature construction for 2MV replay data."""

from __future__ import annotations

import csv
from dataclasses import dataclass
from datetime import datetime
import math
from pathlib import Path
from statistics import mean, pstdev
from typing import Iterable

from governor import FeatureVector


REQUIRED = {"timestamp", "close", "volume", "spread_ticks"}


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


@dataclass(frozen=True)
class Sample:
    timestamp: datetime
    session: str
    features: FeatureVector
    close: float
    forward_close: float | None = None


def load_csv(path: str | Path) -> list[MarketRow]:
    rows: list[MarketRow] = []
    with open(path, newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        missing = REQUIRED - set(reader.fieldnames or ())
        if missing:
            raise ValueError(f"missing columns: {sorted(missing)}")
        for raw in reader:
            ts = datetime.fromisoformat(raw["timestamp"].replace("Z", "+00:00"))
            value = lambda key, default="0": float(raw.get(key, default) or default)
            rows.append(MarketRow(
                timestamp=ts,
                close=value("close"), high=value("high", raw["close"]),
                low=value("low", raw["close"]), volume=value("volume"),
                aggression=value("aggression"), spread_ticks=value("spread_ticks"),
                pnl_reais=value("pnl_reais"), peak_pnl_reais=value("peak_pnl_reais"),
                consecutive_losses=int(value("consecutive_losses")),
                data_age_ms=value("data_age_ms"),
                session=raw.get("session") or ts.date().isoformat(),
            ))
    if any(b.timestamp <= a.timestamp for a, b in zip(rows, rows[1:])):
        raise ValueError("timestamps must be strictly increasing")
    return rows


def build_samples(rows: Iterable[MarketRow], window: int = 20,
                  forward_horizon: int = 5) -> list[Sample]:
    data = list(rows)
    if window < 5 or forward_horizon < 1:
        raise ValueError("invalid window/horizon")
    output: list[Sample] = []
    for i in range(window, len(data)):
        current = data[i]
        history = data[i - window:i + 1]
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
        forward = data[i + forward_horizon].close if i + forward_horizon < len(data) else None
        output.append(Sample(current.timestamp, current.session, vector,
                             current.close, forward))
    return output
