"""Exploratory quote-inferred benchmark; never promotes models."""
from types import SimpleNamespace
from .research_labels import label_windows
from .research_split import chronological_split
from .research_benchmark import benchmark
from .research_selective import evaluate_ensemble

def compare_pretrade(windows, *, symbol, security_id, horizon, threshold_ticks,
                     validation_start, test_start, embargo_ns=0):
    rows=[]
    for row in windows:
        if row.get("schema")!="quote_inferred_pretrade_v1" or row.get("security_id")!=security_id or row.get("aggressor_verified") is not False or row.get("training_approved") is not False or len(row["inputs"])!=6:
            raise ValueError("Unexpected pretrade schema")
        rows.append(dict(row,symbol=symbol))
    labeled=label_windows(rows,horizon=horizon,threshold_ticks=threshold_ticks)
    split=chronological_split(labeled,validation_start=validation_start,
                              test_start=test_start,embargo_ns=embargo_ns)
    def adapt(items):
        if not 1<=len(items)<=5000:
            raise ValueError("Experimental capacity exceeded")
        return tuple(SimpleNamespace(symbol=symbol,start_ns=r["start_ns"],
            end_ns=r["end_ns"],label_end_ns=r["label_end_ns"],
            inputs=tuple(r["inputs"])+(0,0),target=r["target_direction"]) for r in items)
    train,validation=adapt(split.train),adapt(split.validation)
    return dict(scores=benchmark(train,validation),ensemble=evaluate_ensemble(train,validation),
                train_count=len(train),validation_count=len(validation),
                test_count=len(split.test),purged=len(split.purged),
                final_test_used=False,aggressor_verified=False,
                training_approved=False,live_approved=False,mode="PAPER_ONLY")
