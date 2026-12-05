"""Causal exploratory flow regimes, not trend or institutional identification."""
from dataclasses import dataclass
from fractions import Fraction

@dataclass(frozen=True)
class FlowPolicy:
    min_coverage: Fraction
    min_delta: Fraction
    min_imbalance: Fraction
    max_spread_ticks: int

def classify_flow(inputs, *, policy):
    for x in (policy.min_coverage, policy.min_delta, policy.min_imbalance):
        if not isinstance(x,Fraction) or not 0 < x <= 1:
            raise ValueError("Invalid ratio threshold")
    if type(policy.max_spread_ticks) is not int or policy.max_spread_ticks < 0:
        raise ValueError("Invalid spread threshold")
    if len(inputs)!=7:
        raise ValueError("Expected joint_v1 inputs")
    delta,coverage,spread,imbalance,offset,pressure,activity=inputs
    if any(x is None for x in inputs):
        return "missing_data"
    if any(type(x) not in (int,Fraction) for x in inputs):
        raise ValueError("Expected exact numeric inputs")
    if not (-1<=delta<=1 and 0<=coverage<=1 and -1<=imbalance<=1 and spread>=0 and activity>=0):
        raise ValueError("Invalid microstructure input")
    if coverage<policy.min_coverage:
        return "low_coverage"
    if spread>policy.max_spread_ticks:
        return "wide_spread"
    if abs(delta)<policy.min_delta or abs(imbalance)<policy.min_imbalance:
        return "weak_flow"
    if delta*imbalance<0:
        return "conflicting_flow"
    return "buy_pressure" if delta>0 else "sell_pressure"

def guarded_decision(model, inputs, *, policy, min_agreement):
    regime=classify_flow(inputs,policy=policy)
    direction=None
    if regime in ("buy_pressure","sell_pressure"):
        candidate=model.decide(inputs,min_agreement=min_agreement).direction
        if candidate == (1 if regime=="buy_pressure" else -1):
            direction=candidate
    return dict(regime=regime,direction=direction,mode="PAPER_ONLY",
                training_approved=False,live_approved=False)
