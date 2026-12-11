"""Rolling experimental evaluation with fixed settings and untouched holdout."""
from fractions import Fraction
from .research_walk_forward import walk_forward
from .research_ensemble import fit_ensemble
from .research_selective import selective_metrics

def evaluate_walk(samples,*,start_ns,stop_ns,train_ns,test_ns,holdout_start_ns,embargo_ns=0,min_agreement=Fraction(3,4),max_folds=100):
    if type(holdout_start_ns) is not int or stop_ns>holdout_start_ns:
        raise ValueError("Final holdout must remain untouched")
    rows=[]
    for s in samples:
        if s.start_ns>=holdout_start_ns or s.label_end_ns>holdout_start_ns:
            continue
        rows.append(dict(symbol=s.symbol,start_ns=s.start_ns,end_ns=s.end_ns,label_end_ns=s.label_end_ns,sample=s))
    if len({r["symbol"] for r in rows})!=1:
        raise ValueError("One contract required")
    folds=walk_forward(rows,start_ns=start_ns,stop_ns=stop_ns,train_ns=train_ns,test_ns=test_ns,embargo_ns=embargo_ns,max_folds=max_folds)
    reports=[]
    actual=[]
    predicted=[]
    for fold in folds:
        train=tuple(r["sample"] for r in fold.train)
        validation=tuple(r["sample"] for r in fold.test)
        model=fit_ensemble(train)
        a=tuple(s.target for s in validation)
        p=tuple(model.decide(s.inputs,min_agreement=min_agreement).direction for s in validation)
        reports.append(dict(start=fold.test_start,end=fold.test_end,train_count=len(train),metrics=selective_metrics(a,p)))
        actual.extend(a)
        predicted.extend(p)
    return dict(folds=tuple(reports),aggregate=selective_metrics(actual,predicted),final_test_used=False,training_approved=False,mode="PAPER_ONLY")
