"""Expanding-window exploratory evaluation in capture event order."""
from itertools import islice
from types import SimpleNamespace
from .research_trade_windows import event_samples
from .research_ensemble import fit_ensemble
from .research_selective import selective_metrics
from .research_baseline import classification_metrics, fit_majority

def walk_events(trades, *, window=100, threshold_ticks=1, feature_set='original'):
    rows=tuple(islice(trades,100001))
    samples=event_samples(rows,window=window,threshold_ticks=threshold_ticks,feature_set=feature_set)["samples"]
    n=len(samples)
    if not 20<=n<=5000:
        raise ValueError("Walk requires 20 to 5000 samples")
    actual,accepted,unanimous,persistence=[],[],[],[]
    folds=[]
    majority=[]
    for k in range(5,10):
        start,end=n*k//10,n*(k+1)//10
        validation=samples[start:end]
        train=tuple(s for s in samples[:start] if s["label_end"]<=validation[0]["start"])
        model=fit_ensemble(tuple(SimpleNamespace(inputs=s["inputs"],target=s["target"]) for s in train))
        reference=fit_majority(SimpleNamespace(target=s["target"]) for s in train)
        a=[s["target"] for s in validation]
        majority.extend([reference]*len(a))
        d=[model.decide(s["inputs"]) for s in validation]
        p=[1 if s["inputs"][0]>=threshold_ticks else -1 if s["inputs"][0]<=-threshold_ticks else 0 for s in validation]
        actual.extend(a)
        accepted.extend(v.direction for v in d)
        unanimous.extend(v.direction if v.agreement==1 else None for v in d)
        persistence.extend(p)
        folds.append(dict(train_count=len(train),validation_count=len(a),purged=start-len(train),
            train_label_end=train[-1]["label_end"],validation_start=validation[0]["start"],
            majority_class=reference,majority=classification_metrics(a,[reference]*len(a)),
            agreement_75=selective_metrics(a,[v.direction for v in d])))
    return dict(folds=folds,majority=classification_metrics(actual,majority),agreement_75=selective_metrics(actual,accepted),
        agreement_100=selective_metrics(actual,unanimous),persistence=classification_metrics(actual,persistence),
        feature_set=feature_set,purpose="EXPLORATORY_ONLY",mode="PAPER_ONLY",order_basis="capture_event_order",
        final_test_used=False,provenance_verified=False,performance_evidence=False,training_approved=False)
