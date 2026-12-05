"""Discrete trade-only states; missing evidence is not neutral evidence."""
from fractions import Fraction
from dataclasses import dataclass

@dataclass(frozen=True)
class StatePolicy:
    min_coverage: Fraction
    delta_threshold: Fraction
    vwap_distance_ticks: int
    max_age_ns: int

def market_state(snapshot, *, last_price_ticks, policy):
    for x in (policy.min_coverage,policy.delta_threshold):
        if not isinstance(x,Fraction) or not 0<x<=1:
            raise ValueError("Invalid ratio")
    for x in (policy.vwap_distance_ticks,policy.max_age_ns,last_price_ticks):
        if type(x) is not int or x<=0:
            raise ValueError("Invalid threshold or price")
    symbol=snapshot["symbol"]
    if symbol[:3] not in ("WIN","WDO"):
        raise ValueError("Unsupported instrument")
    age=snapshot["as_of_ns"]-snapshot["last_trade_ns"]
    p=snapshot["profile"]
    if age<0 or age>policy.max_age_ns or p["aggression_coverage"]<policy.min_coverage:
        return None
    delta=Fraction(p["delta"],p["total_volume"])
    offset=last_price_ticks-p["vwap_ticks"]
    def band(x,t):
        return 1 if x>=t else -1 if x<=-t else 0
    absorption=snapshot["absorption"]
    candidate=absorption["candidate"] if absorption else None
    code={None:0,"possible_buy_absorption":1,"possible_sell_absorption":-1}[candidate]
    return (1 if symbol.startswith("WIN") else 2,band(delta,policy.delta_threshold),
            band(offset,policy.vwap_distance_ticks),code,
            int(absorption is not None))
