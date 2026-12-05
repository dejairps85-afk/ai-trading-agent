"""Explicit offline retraining cycle; no deployment or live orders."""
from .research_ensemble import fit_ensemble
from .research_samples import Sample

def retrain_cycle(samples, *, symbol, validation_start_ns, cutoff_ns, min_samples, embargo_ns=0):
    if any(type(v) is not int for v in (validation_start_ns,cutoff_ns,min_samples,embargo_ns)):
        raise ValueError("Invalid policy")
    if not 0<=embargo_ns<=validation_start_ns<cutoff_ns or min_samples<2:
        raise ValueError("Invalid bounds")
    train=[]
    validation=[]
    seen=set()
    for s in samples:
        if not isinstance(s,Sample) or s.symbol!=symbol:
            raise ValueError("Mixed sample identity")
        if not 0<=s.start_ns<=s.end_ns<s.label_end_ns or len(s.inputs)!=8 or type(s.target) is not int or s.target not in (-1,0,1):
            raise ValueError("Invalid sample")
        key=(s.start_ns,s.end_ns)
        if key in seen:
            raise ValueError("Duplicate sample")
        seen.add(key)
        if s.label_end_ns>=cutoff_ns:
            continue
        if s.label_end_ns<validation_start_ns-embargo_ns:
            train.append(s)
        elif s.start_ns>=validation_start_ns:
            validation.append(s)
    train.sort(key=lambda s:(s.start_ns,s.end_ns))
    validation.sort(key=lambda s:(s.start_ns,s.end_ns))
    result=dict(train_count=len(train),validation_count=len(validation),
        mode="PAPER_ONLY",deployment_approved=False,live_approved=False)
    if min(len(train),len(validation))<min_samples or len({s.target for s in train})<2:
        return dict(result,status="insufficient_data",candidate=None)
    candidate=fit_ensemble(train)
    predictions=[candidate.decide(s.inputs).direction for s in validation]
    signals=sum(p is not None for p in predictions)
    correct=sum(p is not None and p==s.target for p,s in zip(predictions,validation))
    return dict(result,status="candidate_trained",candidate=candidate,
        validation_signals=signals,validation_correct=correct)
