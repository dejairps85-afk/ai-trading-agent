"""Isolated model comparison using event indices, not authenticated timestamps."""
from types import SimpleNamespace
from .research_trade_windows import event_samples
from .research_event_split import split_events
from .research_benchmark import benchmark
from itertools import islice

def compare_events(trades, *, window=100, threshold_ticks=1, train_percent=70):
    rows=tuple(islice(trades,100001))
    events=event_samples(rows,window=window,threshold_ticks=threshold_ticks)
    split=split_events(events["samples"],train_percent=train_percent)
    def adapt(part):
        # Legacy benchmark names are positional indices here, never nanoseconds.
        return tuple(SimpleNamespace(symbol=rows[0].symbol,start_ns=r["start"],
            end_ns=r["end"],label_end_ns=r["label_end"],inputs=r["inputs"],
            target=r["target"]) for r in part)
    train,validation=adapt(split["train"]),adapt(split["validation"])
    if len(train)>500:
        raise ValueError("Experimental model capacity exceeded")
    result=benchmark(train,validation)
    return dict(result,feature_names=events["feature_names"],
        purged=split["purged"],window=window,threshold_ticks=threshold_ticks,
        order_basis="capture_event_order",purpose="EXPLORATORY_ONLY",
        provenance_verified=False,performance_evidence=False,training_approved=False)
