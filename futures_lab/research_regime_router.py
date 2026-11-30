"""Paper-only routing of previously selected flow-regime models."""
from .research_flow_regime import classify_flow
from .research_baseline import validate_target


def route_regime(selection, models, inputs, *, symbol, as_of_ns, policy):
    if symbol != selection.symbol:
        raise ValueError("Selection belongs to another contract")
    if type(as_of_ns) is not int or as_of_ns <= selection.validation_end_ns:
        raise ValueError("Decision must follow selection window")
    regime = classify_flow(inputs, policy=policy)
    name = selection.winners.get(regime)
    result = dict(regime=regime, model_id=name, direction=None,
                  mode="PAPER_ONLY", training_approved=False,
                  deployment_approved=False, live_approved=False)
    if regime not in ("buy_pressure", "sell_pressure") or name is None:
        return result
    if name not in models:
        raise ValueError("Selected model unavailable")
    direction = validate_target(models[name].predict(tuple(inputs)+(0,)))
    if direction == (1 if regime == "buy_pressure" else -1):
        result["direction"] = direction
    return result
