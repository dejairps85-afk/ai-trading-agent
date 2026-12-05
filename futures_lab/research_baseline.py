"""Experimental classification reference, not a trading strategy."""
from collections import Counter
from fractions import Fraction

CLASSES=(-1,0,1)

def validate_target(value):
    if type(value) is not int or value not in CLASSES:
        raise ValueError("Invalid class")
    return value

def fit_majority(train):
    counts=Counter(validate_target(s.target) for s in train)
    if not counts:
        raise ValueError("Empty training set")
    return max((0,-1,1),key=lambda c:counts[c])

def classification_metrics(actual,predicted):
    actual=tuple(map(validate_target,actual))
    predicted=tuple(map(validate_target,predicted))
    if not actual or len(actual)!=len(predicted):
        raise ValueError("Invalid evaluation lengths")
    matrix=tuple(tuple(sum(a==c and p==d for a,p in zip(actual,predicted)) for d in CLASSES) for c in CLASSES)
    recalls=tuple(Fraction(row[i],sum(row)) if sum(row) else None for i,row in enumerate(matrix))
    present=[r for r in recalls if r is not None]
    return dict(classes=CLASSES,confusion=matrix,accuracy=Fraction(sum(matrix[i][i] for i in range(3)),len(actual)),
                balanced_accuracy=sum(present)/len(present),recall=recalls,training_approved=False)

def evaluate_baseline(train,validation):
    majority=fit_majority(train)
    actual=tuple(s.target for s in validation)
    return classification_metrics(actual,(majority for _ in actual))
