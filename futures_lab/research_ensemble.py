"""Experimental ensemble; agreement is not calibrated probability."""
from dataclasses import dataclass
from collections import Counter
from fractions import Fraction
from .research_baseline import validate_target
from .research_centroid import fit_centroid
from .research_logistic import fit_logistic
from .research_forest import fit_forest
from .research_boosting import fit_boosting

@dataclass(frozen=True)
class Decision:
    direction: int | None
    agreement: Fraction
    votes: tuple

@dataclass(frozen=True)
class Ensemble:
    models: tuple
    def decide(self,inputs,*,min_agreement=Fraction(3,4)):
        if not isinstance(min_agreement,Fraction) or not Fraction(1,2)<min_agreement<=1:
            raise ValueError("Agreement must exceed half")
        if not self.models:
            raise ValueError("Empty ensemble")
        votes=tuple(validate_target(m.predict(inputs)) for m in self.models)
        label,count=Counter(votes).most_common(1)[0]
        agreement=Fraction(count,len(votes))
        return Decision(label if agreement>=min_agreement else None,agreement,votes)

def fit_ensemble(train):
    train=tuple(train)
    return Ensemble(tuple(fit(train) for fit in (fit_centroid,fit_logistic,fit_forest,fit_boosting)))
