"""Isolated DOL coverage-watermark gate (research only, not wired live).

Separates three clocks that must never be conflated:
- last trade timestamp (feature input; may legitimately lag the cutoff),
- coverage watermark (proof the source delivered everything up to a time),
- ingestion/receipt time (when this process actually saw the data).

An empty query, a quote tick, or the wall clock alone never proves coverage.
Coverage is accepted only from an explicit proof whose source guarantee is
documented. Trade ticks alone feed features; quote/heartbeat ticks never do.
"""
from dataclasses import dataclass, field

@dataclass(frozen=True)
class Tick:
    symbol: str
    time_msc: int
    received_msc: int
    is_trade: bool
    flags: int = 0
    seq: int = 0

@dataclass(frozen=True)
class CoverageProof:
    symbol: str
    covered_until_msc: int
    received_msc: int
    source: str
    guarantee_documented: bool = False

@dataclass
class WatermarkDecision:
    ready: bool
    reason: str
    cutoff_msc: int
    last_trade_msc: int | None
    coverage_watermark_msc: int | None
    feature_ticks: list = field(default_factory=list)
    duplicate_count: int = 0

def evaluate(symbol, cutoff_msc, decision_msc, ticks, proof):
    """Causal decision at decision_msc for features strictly up to cutoff."""
    mine = [t for t in ticks if t.symbol == symbol]
    # A trade belonging to the window but received after the decision would
    # have contaminated it: audit-detect and refuse.
    late = [t for t in mine if t.is_trade and t.time_msc <= cutoff_msc
            and t.received_msc > decision_msc]
    visible = [t for t in mine if t.is_trade and t.time_msc <= cutoff_msc
               and t.received_msc <= decision_msc]
    seen, dups = set(), 0
    for t in visible:
        key = (t.time_msc, t.flags, t.seq)
        if key in seen:
            dups += 1
        seen.add(key)
    last_trade = max((t.time_msc for t in visible), default=None)
    wm = None
    if proof is not None and proof.symbol == symbol:
        wm = proof.covered_until_msc
    base = dict(cutoff_msc=cutoff_msc, last_trade_msc=last_trade,
                coverage_watermark_msc=wm, feature_ticks=list(visible),
                duplicate_count=dups)
    if late:
        return WatermarkDecision(False, "late_tick_in_window", **base)
    if proof is None or proof.symbol != symbol:
        return WatermarkDecision(False, "no_coverage_proof", **base)
    if not proof.guarantee_documented:
        return WatermarkDecision(False, "undocumented_coverage_source", **base)
    if proof.received_msc > decision_msc:
        return WatermarkDecision(False, "proof_received_after_decision", **base)
    if proof.covered_until_msc < cutoff_msc:
        return WatermarkDecision(False, "coverage_gap_before_cutoff", **base)
    # Proven-complete window: zero trades is a valid no-trade interval.
    return WatermarkDecision(True, "coverage_proven", **base)
