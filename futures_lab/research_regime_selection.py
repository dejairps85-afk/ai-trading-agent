"""Exploratory regime selection; directional precision is not profitability."""
from fractions import Fraction
from types import MappingProxyType, SimpleNamespace
from dataclasses import dataclass
from .research_flow_regime import classify_flow
from .research_baseline import validate_target

@dataclass(frozen=True)
class RegimeSelection:
    symbol: str
    validation_end_ns: int
    winners: object
    scores: object
    mode: str = "PAPER_ONLY"
    live_approved: bool = False
    training_approved: bool = False

def select_regime_models(train, validation, *, fitters, policy, min_signals, min_precision):
    train,validation=tuple(train),tuple(validation)
    if not train or not validation or not fitters:
        raise ValueError("Empty experiment")
    if type(min_signals) is not int or min_signals<1 or not isinstance(min_precision,Fraction) or not Fraction(1,2)<min_precision<=1:
        raise ValueError("Invalid selection thresholds")
    for s in train+validation:
        if not 0<=s.start_ns<s.end_ns<=s.label_end_ns or len(s.inputs)!=7:
            raise ValueError("Invalid joint sample")
        validate_target(s.target)
    if len({s.symbol for s in train+validation})!=1 or max(s.label_end_ns for s in train)>min(s.start_ns for s in validation):
        raise ValueError("Mixed contract or temporal overlap")
    regimes=("buy_pressure","sell_pressure")
    groups={r:[] for r in regimes}
    for s in validation:
        r=classify_flow(s.inputs,policy=policy)
        if r in groups:
            groups[r].append(s)
    scores={r:{} for r in regimes}
    for name,fit in sorted(fitters.items()):
        model=fit(tuple(SimpleNamespace(symbol=s.symbol,start_ns=s.start_ns,end_ns=s.end_ns,
            label_end_ns=s.label_end_ns,inputs=s.inputs+(0,),target=s.target) for s in train))
        for r,rows in groups.items():
            side=1 if r=="buy_pressure" else -1
            accepted=[s for s in rows if validate_target(model.predict(s.inputs+(0,)))==side]
            n=len(accepted)
            correct=sum(s.target==side for s in accepted)
            scores[r][name]=(n,Fraction(correct,n) if n else None)
    winners={}
    for r,results in scores.items():
        eligible=[name for name,(n,p) in results.items() if n>=min_signals and p>=min_precision]
        winners[r]=min(eligible,key=lambda name:(-results[name][1],-results[name][0],name)) if eligible else None
    return RegimeSelection(train[0].symbol,max(s.label_end_ns for s in validation),
        MappingProxyType(winners),MappingProxyType({r:MappingProxyType(v) for r,v in scores.items()}))
