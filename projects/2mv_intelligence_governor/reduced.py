"""Explicit reduced fallback: price/volume/aggression, SHADOW only."""

from __future__ import annotations

from dataclasses import dataclass
import math

from governor import Regime


@dataclass(frozen=True)
class ReducedFeatures:
    return_points: float
    range_points: float
    realized_vol: float
    volume_z: float
    aggression_abs_z: float
    efficiency_ratio: float

    def values(self) -> tuple[float, ...]:
        return (self.return_points, self.range_points, self.realized_vol,
                self.volume_z, self.aggression_abs_z, self.efficiency_ratio)


class ReducedShadowClassifier:
    """Small diagnostic model. It cannot emit an effective trading action."""

    def __init__(self) -> None:
        self.centroids: dict[Regime, tuple[float, ...]] = {}

    def fit(self, rows: list[tuple[ReducedFeatures, Regime]]) -> None:
        grouped: dict[Regime, list[tuple[float, ...]]] = {}
        for features, regime in rows:
            grouped.setdefault(regime, []).append(features.values())
        if len(grouped) < 2:
            raise ValueError("at least two regimes required")
        self.centroids = {label: tuple(sum(row[i] for row in group) / len(group)
                                       for i in range(6))
                          for label, group in grouped.items()}

    def recommend(self, features: ReducedFeatures) -> dict:
        if not self.centroids:
            return {"regime": Regime.UNKNOWN.value, "effective_action": "hold",
                    "reason": "untrained_reduced_shadow"}
        distances = {label: math.dist(features.values(), centroid)
                     for label, centroid in self.centroids.items()}
        regime = min(distances, key=distances.get)
        return {"regime": regime.value, "effective_action": "hold",
                "reason": "reduced_shadow_only"}
