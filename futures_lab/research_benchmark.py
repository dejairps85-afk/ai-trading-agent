"""Offline model comparison; final test partition remains untouched."""
from .research_baseline import evaluate_baseline, classification_metrics
from .research_centroid import fit_centroid
from .research_logistic import fit_logistic
from .research_forest import fit_forest
from .research_boosting import fit_boosting

def benchmark(train, validation):
    train,validation=tuple(train),tuple(validation)
    if not train or not validation:
        raise ValueError("Empty partition")
    for s in train+validation:
        if not 0<=s.start_ns<s.end_ns<=s.label_end_ns:
            raise ValueError("Invalid sample horizon")
    if max(s.label_end_ns for s in train)>min(s.start_ns for s in validation):
        raise ValueError("Temporal overlap")
    if {s.symbol for s in train}!={s.symbol for s in validation} or len({s.symbol for s in train})!=1:
        raise ValueError("Benchmark requires one consistent contract")
    actual=tuple(s.target for s in validation)
    scores={"majority":evaluate_baseline(train,validation)}
    for name,fit in (("centroid",fit_centroid),("logistic",fit_logistic),("forest",fit_forest),("boosting",fit_boosting)):
        model=fit(train)
        scores[name]=classification_metrics(actual,(model.predict(s.inputs) for s in validation))
    return dict(scores=scores,train_count=len(train),validation_count=len(validation),
                final_test_used=False,training_approved=False,mode="PAPER_ONLY")
