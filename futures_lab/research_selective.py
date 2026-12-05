"""Offline selective classification metrics; abstention is not neutral."""
from fractions import Fraction
from .research_baseline import validate_target, classification_metrics
from .research_ensemble import fit_ensemble

def selective_metrics(actual, decisions):
    actual=tuple(map(validate_target,actual))
    decisions=tuple(decisions)
    if not actual or len(actual)!=len(decisions):
        raise ValueError("Invalid evaluation lengths")
    accepted=[(a,validate_target(d)) for a,d in zip(actual,decisions) if d is not None]
    correct=sum(a==d for a,d in accepted)
    n=len(actual)
    k=len(accepted)
    directional=[(a,d) for a,d in accepted if d in (-1,1)]
    neutral=sum(d==0 for a,d in accepted)
    directional_correct=sum(a==d for a,d in directional)
    directional_count=len(directional)
    return dict(directional_signals=directional_count,neutral_predictions=neutral,
                directional_correct=directional_correct,
                directional_wrong_way=sum(a==-d for a,d in directional),
                directional_flat_outcomes=sum(a==0 for a,d in directional),
                directional_accuracy=Fraction(directional_correct,directional_count) if directional_count else None,
                directional_coverage=Fraction(directional_count,n),
                total=n,accepted=k,abstained=n-k,coverage=Fraction(k,n),
                abstention_rate=Fraction(n-k,n),
                selective_accuracy=Fraction(correct,k) if k else None,
                correct_fraction_all=Fraction(correct,n),
                accepted_metrics=classification_metrics(*zip(*accepted)) if k else None,
                coverage_by_class={c:Fraction(sum(a==c and d is not None for a,d in zip(actual,decisions)),actual.count(c)) if c in actual else None for c in (-1,0,1)},
                training_approved=False)

def evaluate_ensemble(train,validation,*,min_agreement=Fraction(3,4)):
    train,validation=tuple(train),tuple(validation)
    if not train or not validation:
        raise ValueError("Empty partition")
    if any(not 0<=s.start_ns<s.end_ns<=s.label_end_ns for s in train+validation):
        raise ValueError("Invalid horizon")
    if max(s.label_end_ns for s in train)>min(s.start_ns for s in validation):
        raise ValueError("Temporal overlap")
    if len({s.symbol for s in train+validation})!=1:
        raise ValueError("Mixed contracts")
    model=fit_ensemble(train)
    return selective_metrics((s.target for s in validation),(model.decide(s.inputs,min_agreement=min_agreement).direction for s in validation))
