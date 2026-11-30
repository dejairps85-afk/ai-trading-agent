"""Paper-only routing of causal joint microstructure windows."""
from .research_joint_inputs import joint_inputs
from .research_monitored_router import monitored_route


def route_joint_window(joint, selection, models, *, symbol, as_of_ns,
                       max_age_ns, policy, store, window, min_decline):
    if type(as_of_ns) is not int or type(max_age_ns) is not int or max_age_ns<=0:
        raise ValueError("Invalid observation timing")
    features=joint_inputs(joint)
    if features["symbol"]!=symbol:
        raise ValueError("Joint contract mismatch")
    start,end=features["start_ns"],features["end_ns"]
    if type(start) is not int or type(end) is not int or not 0<=start<end:
        raise ValueError("Invalid feature window")
    base=dict(symbol=symbol,feature_schema=features["schema"],
              observed_ns=end,as_of_ns=as_of_ns,mode="PAPER_ONLY",
              training_approved=False,live_approved=False)
    if not 0<=as_of_ns-end<=max_age_ns:
        return dict(base,direction=None,shadow_direction=None,
                    reason="invalid_feature_time")
    if start<=selection.validation_end_ns:
        return dict(base,direction=None,shadow_direction=None,
                    reason="window_overlaps_selection")
    result=monitored_route(selection,models,features["inputs"],symbol=symbol,
        as_of_ns=as_of_ns,policy=policy,store=store,window=window,
        min_decline=min_decline)
    return dict(result,**base)
