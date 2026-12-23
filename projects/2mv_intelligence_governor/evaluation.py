"""Counterfactual evaluation of the governor against original 2MV trades."""

from __future__ import annotations

import csv
from dataclasses import dataclass, replace
from datetime import datetime
from pathlib import Path
from typing import Iterable

from dataset import Sample
from governor import Action, CentroidRegimeClassifier, SimulatorPolicy


@dataclass(frozen=True)
class Trade:
    session: str
    entry_timestamp: datetime
    exit_timestamp: datetime
    net_pnl: float


@dataclass(frozen=True)
class Performance:
    trades: int
    net_pnl: float
    max_drawdown: float
    wins: int
    losses: int


@dataclass(frozen=True)
class Comparison:
    baseline: Performance
    governed: Performance
    allowed: int
    blocked: int
    unmatched: int


def load_trades(path: str | Path) -> list[Trade]:
    output: list[Trade] = []
    with open(path, newline="", encoding="utf-8-sig") as handle:
        for row in csv.DictReader(handle):
            entry = datetime.fromisoformat(row["entry_timestamp"].replace("Z", "+00:00"))
            exit_at = datetime.fromisoformat(row["exit_timestamp"].replace("Z", "+00:00"))
            output.append(Trade(row.get("session") or entry.date().isoformat(),
                                entry, exit_at, float(row["net_pnl"])))
    return sorted(output, key=lambda trade: trade.entry_timestamp)


def performance(pnls: Iterable[float]) -> Performance:
    values = list(pnls)
    equity = peak = drawdown = 0.0
    for value in values:
        equity += value
        peak = max(peak, equity)
        drawdown = max(drawdown, peak - equity)
    return Performance(len(values), sum(values), drawdown,
                       sum(value > 0 for value in values),
                       sum(value < 0 for value in values))


def compare(samples: Iterable[Sample], trades: Iterable[Trade],
            model: CentroidRegimeClassifier, policy: SimulatorPolicy) -> Comparison:
    ordered_samples = sorted(samples, key=lambda sample: sample.timestamp)
    original = list(trades)
    governed: list[float] = []
    allowed = blocked = unmatched = 0
    sample_index = 0
    latest: Sample | None = None
    for trade in original:
        if trade.entry_timestamp.tzinfo is None or trade.exit_timestamp.tzinfo is None:
            raise ValueError("trade timestamps require timezone")
        while (sample_index < len(ordered_samples)
               and ordered_samples[sample_index].timestamp <= trade.entry_timestamp):
            latest = ordered_samples[sample_index]
            sample_index += 1
        if latest is None or latest.session != trade.session:
            unmatched += 1
            continue
        if latest.timestamp.tzinfo is None or latest.timestamp > trade.entry_timestamp:
            blocked += 1
            continue
        elapsed_ms = (trade.entry_timestamp - latest.timestamp).total_seconds() * 1000
        effective = replace(latest.features,
                            data_age_ms=latest.features.data_age_ms + elapsed_ms)
        prediction = model.predict(latest.features)
        decision = policy.decide(effective, prediction, account_mode="SIMULATOR")
        if decision.action is Action.ALLOW:
            governed.append(trade.net_pnl)
            allowed += 1
        else:
            blocked += 1
    return Comparison(performance(trade.net_pnl for trade in original),
                      performance(governed), allowed, blocked, unmatched)
