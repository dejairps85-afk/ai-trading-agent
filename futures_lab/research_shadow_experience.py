"""Persist adaptive shadow decisions; outcomes must be simulated, not live."""
import hashlib
import json
from decimal import Decimal
from .research_monitored_router import monitored_route


def observe_shadow(selection, models, inputs, *, symbol, as_of_ns,
                   policy, store, window, min_decline):
    inputs = tuple(inputs)
    result = monitored_route(selection, models, inputs, symbol=symbol,
        as_of_ns=as_of_ns, policy=policy, store=store, window=window,
        min_decline=min_decline)
    side = result.get("shadow_direction")
    if side is None:
        return dict(result, experience_id=None)
    identity = ["adaptive_shadow_v1", symbol, result["model_id"],
                selection.validation_end_ns, result["regime"], as_of_ns]
    key = hashlib.sha256(json.dumps(identity, separators=(",", ":")).encode()).hexdigest()
    stored_key = store.record(id=key, symbol=symbol, model=result["model_id"],
        decision_ns=as_of_ns, direction=side,
        features={"kind":"adaptive_shadow_v1", "regime":result["regime"],
                  "selection_end_ns":selection.validation_end_ns,
                  "monitor_status":result["monitor_status"],
                  "inputs":[str(x) for x in inputs],
                  "paper_signal":result["direction"]})
    return dict(result, experience_id=stored_key if stored_key is not None else key)


def settle_shadow(store, *, experience_id, observed_ns, simulated_net):
    if not isinstance(simulated_net, Decimal) or not simulated_net.is_finite():
        raise ValueError("Expected finite simulated net")
    row = store.db.execute("SELECT features,direction FROM decisions WHERE id=?",
                           (experience_id,)).fetchone()
    if row is None or json.loads(row[0]).get("kind") != "adaptive_shadow_v1" or row[1] not in (-1,1):
        raise ValueError("Unknown shadow experience")
    store.resolve(id=experience_id, observed_ns=observed_ns, net=simulated_net)
    return dict(mode="PAPER_ONLY", training_approved=False, live_approved=False)
