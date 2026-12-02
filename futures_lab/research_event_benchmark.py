"""Isolated model comparison using event indices, not authenticated timestamps."""
from types import SimpleNamespace
from .research_trade_windows import event_samples
from .research_event_split import split_events
from .research_benchmark import benchmark
from itertools import islice
from .research_ensemble import fit_ensemble
from .research_selective import selective_metrics
from .research_baseline import classification_metrics

def compare_events(trades, *, window=100, threshold_ticks=1, train_percent=70, walk_forward=False, feature_set='original'):
    if type(walk_forward) is not bool:
        raise TypeError('Invalid walk-forward option')
    rows=tuple(islice(trades,100001))
    events=event_samples(rows,window=window,threshold_ticks=threshold_ticks,feature_set=feature_set)
    split=split_events(events["samples"],train_percent=train_percent)
    def adapt(part):
        # Legacy benchmark names are positional indices here, never nanoseconds.
        return tuple(SimpleNamespace(symbol=rows[0].symbol,start_ns=r["start"],
            end_ns=r["end"],label_end_ns=r["label_end"],inputs=r["inputs"],
            target=r["target"]) for r in part)
    train,validation=adapt(split["train"]),adapt(split["validation"])
    if len(train)>5000:
        raise ValueError("Experimental model capacity exceeded")
    result=benchmark(train,validation)
    ensemble=fit_ensemble(train)
    actual=tuple(s.target for s in validation)
    votes=tuple(ensemble.decide(s.inputs) for s in validation)
    result["ensemble"]={
        "agreement_75":selective_metrics(actual,(d.direction for d in votes)),
        "agreement_100":selective_metrics(actual,(d.direction if d.agreement==1 else None for d in votes)),
        "agreement_is_probability":False}
    result["persistence"]=classification_metrics(actual,tuple(
        1 if s.inputs[0]>=threshold_ticks else -1 if s.inputs[0]<=-threshold_ticks else 0
        for s in validation))
    if walk_forward:
        from .research_event_walk import walk_events
        result['walk_forward']=walk_events(rows,window=window,threshold_ticks=threshold_ticks,feature_set=feature_set)
    return dict(result,feature_names=events["feature_names"],
        purged=split["purged"],window=window,threshold_ticks=threshold_ticks,
        order_basis="capture_event_order",feature_set=feature_set,purpose="EXPLORATORY_ONLY",
        provenance_verified=False,performance_evidence=False,training_approved=False)
