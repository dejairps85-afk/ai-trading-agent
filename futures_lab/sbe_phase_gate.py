"""Causal gate for exploratory packet-boundary SuperDOM measurements.

An uncrossed book alone is not evidence of continuous trading. Require
explicitly verified status semantics and uninterrupted neighboring packets.
No eligibility for training or live orders is granted.
"""
from dataclasses import dataclass
from .sbe_superdom_features import _levels
from .umdf_ofi import ranked_ofi


@dataclass(frozen=True)
class Boundary:
    sequence: int
    version: int
    security_id: int
    status: str
    levels: tuple | None
    reset: bool = False


class PhaseGate:
    def __init__(self, *, security_id, continuous_statuses, status_mapping_verified=False, depth=5):
        if type(security_id) is not int or security_id<=0 or type(depth) is not int or not 1<=depth<=10:
            raise ValueError("Invalid gate configuration")
        if isinstance(continuous_statuses,str):
            raise ValueError("Expected collection of status names")
        self.continuous_statuses=frozenset(continuous_statuses)
        if any(not isinstance(s,str) or not s or s.lower() in ("unknown","none") for s in self.continuous_statuses):
            raise ValueError("Invalid status name")
        self.security_id=security_id
        self.depth=depth
        self.status_mapping_verified=status_mapping_verified is True
        self.previous=None

    def observe(self, *, sequence, version, security_id, status, orders, reset=False):
        if type(sequence) is not int or not 0<=sequence<1<<32 or type(version) is not int or not 0<=version<65535:
            self.previous=None
            raise ValueError("Invalid packet identity")
        if type(security_id) is not int or security_id!=self.security_id:
            self.previous=None
            raise ValueError("Wrong instrument")
        reasons=[]
        if not self.status_mapping_verified: reasons.append("status_mapping_unverified")
        if status not in self.continuous_statuses: reasons.append("not_continuous")
        if reset: reasons.append("reset")
        try:
            levels=_levels(orders,self.depth)
            if any(len(side)<self.depth for side in levels):
                reasons.append("insufficient_depth")
        except ValueError:
            levels=None
            reasons.append("invalid_book")
        prev=self.previous
        self.previous=Boundary(sequence,version,security_id,status,levels) if not reasons else None
        if prev is None:
            reasons.append("no_valid_previous_boundary")
        elif prev.version!=version or sequence!=prev.sequence+1:
            reasons.append("sequence_discontinuity")
        elif prev.status!=status:
            reasons.append("status_transition")
        ofi=ranked_ofi(prev.levels,levels,self.depth) if not reasons else None
        return {"accepted":not reasons,"reasons":tuple(reasons),"packet_ofi_proxy":ofi,
                "training_approved":False,"live_approved":False,"mode":"PAPER_ONLY"}
