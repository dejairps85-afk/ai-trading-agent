"""Causal-feature / forward-label separation for supervised training."""

from __future__ import annotations

from dataclasses import dataclass

from dataset import Sample
from governor import Regime


@dataclass(frozen=True)
class LabelConfig:
    max_spread_ticks: float = 2.0
    stressed_atr_points: float = 220.0
    slow_volume_z: float = -0.5
    directional_efficiency: float = 0.45
    directional_forward_points: float = 80.0
    choppy_efficiency: float = 0.22


def label_sample(sample: Sample, config: LabelConfig = LabelConfig()) -> Regime:
    """Labels use a later close only during training; features never do."""
    f = sample.features
    if sample.forward_close is None:
        return Regime.UNKNOWN
    if f.spread_ticks > config.max_spread_ticks or f.atr_points > config.stressed_atr_points:
        return Regime.STRESSED
    forward_move = abs(sample.forward_close - sample.close)
    if f.volume_z <= config.slow_volume_z and f.efficiency_ratio < config.choppy_efficiency:
        return Regime.SLOW_SIDEWAYS
    if (f.efficiency_ratio >= config.directional_efficiency
            and forward_move >= config.directional_forward_points):
        return Regime.LIQUID_DIRECTIONAL
    return Regime.LIQUID_CHOPPY
