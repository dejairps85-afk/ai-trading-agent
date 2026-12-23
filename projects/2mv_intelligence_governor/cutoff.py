"""Training-only cutoff hypothesis and prospective evaluation."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable


@dataclass(frozen=True)
class EquityPoint:
    session: str
    minute_of_day: int
    pnl_reais: float
    session_status: str = "complete"


@dataclass(frozen=True)
class CutoffPolicy:
    minute_of_day: int
    min_pnl_reais: float
    training_sessions: tuple[str, ...]


@dataclass(frozen=True)
class CutoffResult:
    original_total: float
    protected_total: float
    triggered_sessions: int
    excluded_censored: int


def _sessions(points: Iterable[EquityPoint]) -> dict[str, list[EquityPoint]]:
    grouped: dict[str, list[EquityPoint]] = {}
    for point in points:
        grouped.setdefault(point.session, []).append(point)
    return {name: sorted(values, key=lambda p: p.minute_of_day)
            for name, values in grouped.items()}


def learn_cutoff(points: Iterable[EquityPoint], candidate_minutes: Iterable[int],
                 candidate_pnls: Iterable[float]) -> CutoffPolicy:
    grouped = _sessions(points)
    complete = {name: values for name, values in grouped.items()
                if values and all(p.session_status == "complete" for p in values)}
    if not complete:
        raise ValueError("no complete training sessions")
    best: tuple[float, int, float] | None = None
    for minute in candidate_minutes:
        for threshold in candidate_pnls:
            total = 0.0
            for values in complete.values():
                trigger = next((p.pnl_reais for p in values
                                if p.minute_of_day >= minute and p.pnl_reais >= threshold), None)
                total += trigger if trigger is not None else values[-1].pnl_reais
            candidate = (total, -minute, threshold)
            if best is None or candidate > best:
                best = candidate
    assert best is not None
    return CutoffPolicy(-best[1], best[2], tuple(sorted(complete)))


def evaluate_cutoff(policy: CutoffPolicy, points: Iterable[EquityPoint]) -> CutoffResult:
    grouped = _sessions(points)
    overlap = set(grouped) & set(policy.training_sessions)
    if overlap:
        raise ValueError(f"train/test session overlap: {sorted(overlap)}")
    if grouped and min(grouped) <= max(policy.training_sessions):
        raise ValueError("test sessions must be strictly posterior to training")
    original = protected = 0.0
    triggered = excluded = 0
    for values in grouped.values():
        if not values or any(p.session_status != "complete" for p in values):
            excluded += 1
            continue
        original += values[-1].pnl_reais
        trigger = next((p.pnl_reais for p in values
                        if p.minute_of_day >= policy.minute_of_day
                        and p.pnl_reais >= policy.min_pnl_reais), None)
        protected += trigger if trigger is not None else values[-1].pnl_reais
        triggered += int(trigger is not None)
    return CutoffResult(original, protected, triggered, excluded)
