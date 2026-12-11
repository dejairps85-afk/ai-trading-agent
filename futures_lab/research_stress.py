"""Execution sensitivity on identical predictions, never optimize on holdout."""
from dataclasses import dataclass
from decimal import Decimal
from .research_signal_replay import replay_signals
from .research_financial_report import financial_report

@dataclass(frozen=True)
class Stress:
    name: str
    extra_latency_ns: int=0
    extra_slippage_ticks: int=0
    extra_fee_per_side: Decimal=Decimal(0)

def stress_test(signals,quotes,scenarios,**execution):
    signals,quotes,scenarios=tuple(signals),tuple(quotes),tuple(scenarios)
    if not 1<=len(scenarios)<=20:
        raise ValueError("Invalid scenario count")
    names=set()
    for s in scenarios:
        if not isinstance(s.name,str) or not s.name.strip() or s.name in names:
            raise ValueError("Invalid scenario name")
        names.add(s.name)
        if any(type(v) is not int or v<0 for v in (s.extra_latency_ns,s.extra_slippage_ticks)):
            raise ValueError("Invalid stress increment")
        if not isinstance(s.extra_fee_per_side,Decimal) or not s.extra_fee_per_side.is_finite() or s.extra_fee_per_side<0:
            raise ValueError("Invalid stress fee")
    output={}
    for s in scenarios:
        options=dict(execution)
        options["latency_ns"]+=s.extra_latency_ns
        options["slippage_ticks"]+=s.extra_slippage_ticks
        options["fee_per_side"]+=s.extra_fee_per_side
        replay=replay_signals(signals,quotes,**options)
        output[s.name]=financial_report(replay,initial_equity=options["initial_equity"])
    return dict(scenarios=output,mode="PAPER_ONLY",training_approved=False)
