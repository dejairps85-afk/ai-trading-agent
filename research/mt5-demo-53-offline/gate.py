"""Offline proof of concept. No MT5 import and no network/broker adapter."""
from dataclasses import dataclass
from math import isfinite
from contextlib import closing
from sqlite3 import connect

REFERENCE_CUT = 0.60
EXPERIMENT_CUT = 0.53
DIRECTIONAL_MODEL = "paired_original"
DIRECTIONAL_TARGET = "candidate_side_correct_vwap_k11_k21"

@dataclass(frozen=True)
class Context:
    account_verified_demo: bool
    independent_clock_validated: bool
    broker_state_reconciled: bool
    now_utc: float
    bid_ask_utc: float
    open_positions: int
    pending_orders: int
    daily_net_centavos: int
    worst_case_budget_centavos: int
    protection_verified: bool
    session_authorized: bool

@dataclass(frozen=True)
class Signal:
    key: str
    model: str
    target: str
    side: int
    probability: float
    persisted_utc: float
    deadline_utc: float
    causal_integrity: bool

def reject(ctx, sig, cut=EXPERIMENT_CUT):
    if not ctx.account_verified_demo: return "not_verified_demo"
    if not ctx.independent_clock_validated: return "unverified_clock"
    if not ctx.session_authorized: return "outside_authorized_session"
    if not ctx.broker_state_reconciled: return "state_unknown"
    if ctx.open_positions != 0 or ctx.pending_orders != 0: return "not_flat"
    if not ctx.protection_verified: return "protection_unverified"
    if not (type(ctx.daily_net_centavos) is int and
            type(ctx.worst_case_budget_centavos) is int and
            ctx.worst_case_budget_centavos > 0 and
            ctx.daily_net_centavos > -25000 and
            ctx.daily_net_centavos - ctx.worst_case_budget_centavos >= -25000):
        return "daily_loss_budget"
    if (sig.model != DIRECTIONAL_MODEL or sig.target != DIRECTIONAL_TARGET or
            not sig.key or type(sig.side) is not int or sig.side not in (-1, 1)):
        return "no_pinned_direction"
    if not sig.causal_integrity: return "unverified_signal_chain"
    times = (ctx.now_utc, ctx.bid_ask_utc, sig.persisted_utc, sig.deadline_utc)
    if not all(isfinite(t) for t in times): return "bad_timestamp"
    if not 0 <= ctx.now_utc - ctx.bid_ask_utc <= 2: return "stale_quote"
    if not 0 <= ctx.now_utc - sig.persisted_utc <= 2 or ctx.now_utc >= sig.deadline_utc:
        return "stale_signal"
    if not (isfinite(cut) and EXPERIMENT_CUT <= cut <= 1 and isfinite(sig.probability)
            and cut <= sig.probability <= 1):
        return "below_cut_or_invalid_probability"
    return None

class FakeExecutor:
    def __init__(self):
        self.sent = []
    def simulate(self, payload):
        self.sent.append(payload)
        return "simulated"

def dispatch_offline(path, snapshot, sig, executor, cut=EXPERIMENT_CUT):
    if type(executor) is not FakeExecutor:
        raise TypeError("only in-process test executor allowed")
    reason = reject(snapshot, sig, cut)
    if reason: return reason
    with closing(connect(path)) as db:
        with db:
            db.execute("CREATE TABLE IF NOT EXISTS attempts(signal_key TEXT PRIMARY KEY, state TEXT NOT NULL)")
            row = db.execute("INSERT OR IGNORE INTO attempts VALUES (?,?)", (sig.key, "uncertain"))
            if row.rowcount != 1: return "duplicate_or_uncertain"
    state = executor.simulate({"side": "buy" if sig.side == 1 else "sell", "contracts": 1})
    with closing(connect(path)) as db:
        with db:
            db.execute("UPDATE attempts SET state=? WHERE signal_key=?", (state, sig.key))
    return state
