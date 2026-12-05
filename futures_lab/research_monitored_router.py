"""Conservative paper-only routing using resolved regime-specific experience."""
from .research_regime_router import route_regime
from .research_learning_monitor import monitor_learning


def monitored_route(selection, models, inputs, *, symbol, as_of_ns,
                    policy, store, window, min_decline):
    result = route_regime(selection, models, inputs, symbol=symbol,
                          as_of_ns=as_of_ns, policy=policy)
    if result["direction"] is None:
        return dict(result, monitor_status="not_applicable")
    regime = result["regime"]

    class RegimeHistory:
        def resolved_before(self, cutoff_ns):
            return tuple(row for row in store.resolved_before(cutoff_ns)
                         if row["features"].get("regime") == regime
                         and row["features"].get("selection_end_ns")
                         == selection.validation_end_ns
                         and row["decision_ns"] > selection.validation_end_ns)

    monitor = monitor_learning(RegimeHistory(), symbol=symbol,
        model=result["model_id"], cutoff_ns=as_of_ns, window=window,
        min_decline=min_decline)
    # Preserve the candidate for shadow evaluation, not execution.
    return dict(result, shadow_direction=result["direction"],
                direction=result["direction"] if monitor["status"] == "no_alert" else None,
                monitor_status=monitor["status"], monitor=monitor)
