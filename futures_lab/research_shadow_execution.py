"""Simulate stored shadow predictions; never submit orders."""
import json
from types import SimpleNamespace
from .research_signal_execution import simulate_signal
from .research_shadow_experience import settle_shadow


def execute_shadow(store, *, experience_id, quotes, **execution):
    row = store.db.execute(
        "SELECT symbol,decision_ns,direction,features FROM decisions WHERE id=?",
        (experience_id,)).fetchone()
    if row is None or json.loads(row[3]).get("kind") != "adaptive_shadow_v1":
        raise ValueError("Unknown shadow experience")
    if store.db.execute("SELECT 1 FROM outcomes WHERE id=?",
                        (experience_id,)).fetchone():
        raise ValueError("Experience already settled")
    symbol, decision_ns, direction, _ = row
    if decision_ns <= 0 or direction not in (-1,1):
        raise ValueError("Invalid shadow decision")
    sample = SimpleNamespace(symbol=symbol, start_ns=decision_ns-1,
                             end_ns=decision_ns)
    result = simulate_signal(sample, direction, quotes, **execution)
    if result["status"] == "closed":
        settle_shadow(store, experience_id=experience_id,
                      observed_ns=result["exit"][0],
                      simulated_net=result["result"].net)
    return dict(result, experience_id=experience_id,
                settled=result["status"] == "closed",
                training_approved=False, live_approved=False)
