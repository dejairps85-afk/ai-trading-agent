"""2MV Intelligence Governor: explainable regime classifier and safe policy."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from enum import Enum
import math
from typing import Iterable, Mapping, Sequence


class Regime(str, Enum):
    LIQUID_DIRECTIONAL = "liquid_directional"
    LIQUID_CHOPPY = "liquid_choppy"
    SLOW_SIDEWAYS = "slow_sideways"
    STRESSED = "stressed"
    UNKNOWN = "unknown"


class Action(str, Enum):
    ALLOW = "allow"
    BLOCK_NEW_ENTRIES = "block_new_entries"
    PROTECT_PROFIT = "protect_profit"
    FLATTEN_SIMULATOR = "flatten_simulator"
    HOLD = "hold"


@dataclass(frozen=True)
class FeatureVector:
    volume_z: float
    aggression_abs_z: float
    spread_ticks: float
    atr_points: float
    realized_vol: float
    efficiency_ratio: float
    speed_points_min: float
    minute_of_day: float
    pnl_reais: float
    peak_pnl_reais: float
    consecutive_losses: float
    data_age_ms: float

    def values(self) -> tuple[float, ...]:
        return tuple(float(v) for v in asdict(self).values())


@dataclass(frozen=True)
class Prediction:
    regime: Regime
    confidence: float
    distances: Mapping[str, float]
    model_version: str


@dataclass(frozen=True)
class Decision:
    action: Action
    reason: str
    regime: Regime
    confidence: float


class CentroidRegimeClassifier:
    """Dependency-free supervised baseline with auditable distances."""

    def __init__(self, version: str = "centroid-v1") -> None:
        self.version = version
        self._means: list[float] = []
        self._scales: list[float] = []
        self._centroids: dict[Regime, list[float]] = {}

    def fit(self, rows: Iterable[tuple[FeatureVector, Regime]]) -> None:
        samples = list(rows)
        if not samples:
            raise ValueError("empty training set")
        width = len(samples[0][0].values())
        columns = [[row[0].values()[i] for row in samples] for i in range(width)]
        self._means = [sum(column) / len(column) for column in columns]
        self._scales = []
        for column, mean in zip(columns, self._means):
            variance = sum((value - mean) ** 2 for value in column) / max(1, len(column) - 1)
            self._scales.append(max(math.sqrt(variance), 1e-9))
        grouped: dict[Regime, list[list[float]]] = {}
        for vector, label in samples:
            if label is not Regime.UNKNOWN:
                grouped.setdefault(label, []).append(self._standardize(vector.values()))
        if len(grouped) < 2:
            raise ValueError("training requires at least two known regimes")
        self._centroids = {
            label: [sum(row[i] for row in group) / len(group) for i in range(width)]
            for label, group in grouped.items()
        }

    def predict(self, vector: FeatureVector) -> Prediction:
        if not self._centroids:
            return Prediction(Regime.UNKNOWN, 0.0, {}, self.version)
        point = self._standardize(vector.values())
        distances = {
            label: math.sqrt(sum((a - b) ** 2 for a, b in zip(point, centroid)))
            for label, centroid in self._centroids.items()
        }
        ordered = sorted(distances.items(), key=lambda item: item[1])
        best_label, best = ordered[0]
        second = ordered[1][1] if len(ordered) > 1 else best + 1.0
        confidence = max(0.0, min(1.0, (second - best) / max(second, 1e-9)))
        return Prediction(best_label, confidence,
                          {label.value: value for label, value in distances.items()},
                          self.version)

    def state(self) -> dict:
        return {
            "version": self.version,
            "means": self._means,
            "scales": self._scales,
            "centroids": {label.value: value for label, value in self._centroids.items()},
        }

    @classmethod
    def from_state(cls, state: Mapping) -> "CentroidRegimeClassifier":
        model = cls(str(state["version"]))
        model._means = [float(v) for v in state["means"]]
        model._scales = [float(v) for v in state["scales"]]
        model._centroids = {Regime(k): [float(v) for v in values]
                            for k, values in state["centroids"].items()}
        return model

    def _standardize(self, values: Sequence[float]) -> list[float]:
        if len(values) != len(self._means):
            raise ValueError("feature width mismatch")
        return [(value - mean) / scale
                for value, mean, scale in zip(values, self._means, self._scales)]


class SimulatorPolicy:
    """Converts predictions into bounded actions; never increases risk."""

    def __init__(self, min_confidence: float = 0.65,
                 protect_after_minute: int = 11 * 60,
                 protect_min_pnl: float = 150.0,
                 max_data_age_ms: float = 1500.0) -> None:
        self.min_confidence = min_confidence
        self.protect_after_minute = protect_after_minute
        self.protect_min_pnl = protect_min_pnl
        self.max_data_age_ms = max_data_age_ms

    def decide(self, features: FeatureVector, prediction: Prediction, *,
               account_mode: str, daily_lock: bool = False) -> Decision:
        if account_mode.upper() != "SIMULATOR":
            return Decision(Action.HOLD, "real_account_forbidden",
                            prediction.regime, prediction.confidence)
        if daily_lock:
            return Decision(Action.BLOCK_NEW_ENTRIES, "daily_lock",
                            prediction.regime, prediction.confidence)
        if features.data_age_ms > self.max_data_age_ms:
            return Decision(Action.BLOCK_NEW_ENTRIES, "stale_data", Regime.UNKNOWN, 0.0)
        if prediction.confidence < self.min_confidence:
            return Decision(Action.BLOCK_NEW_ENTRIES, "low_confidence",
                            prediction.regime, prediction.confidence)
        if prediction.regime is Regime.STRESSED:
            return Decision(Action.FLATTEN_SIMULATOR, "stressed_market",
                            prediction.regime, prediction.confidence)
        if prediction.regime is Regime.SLOW_SIDEWAYS:
            return Decision(Action.BLOCK_NEW_ENTRIES, "slow_sideways",
                            prediction.regime, prediction.confidence)
        if prediction.regime is Regime.LIQUID_CHOPPY:
            giveback = max(0.0, features.peak_pnl_reais - features.pnl_reais)
            if (features.minute_of_day >= self.protect_after_minute
                    and features.pnl_reais >= self.protect_min_pnl and giveback > 0):
                return Decision(Action.PROTECT_PROFIT, "late_choppy_giveback",
                                prediction.regime, prediction.confidence)
            return Decision(Action.BLOCK_NEW_ENTRIES, "liquid_choppy",
                            prediction.regime, prediction.confidence)
        if prediction.regime is Regime.LIQUID_DIRECTIONAL:
            return Decision(Action.ALLOW, "validated_regime",
                            prediction.regime, prediction.confidence)
        return Decision(Action.BLOCK_NEW_ENTRIES, "unknown_regime",
                        prediction.regime, prediction.confidence)
