"""Experimental softmax gradient boosting with regression stumps."""
from dataclasses import dataclass
from .research_centroid import vector
from .research_baseline import validate_target
from math import exp

def softmax(scores):
    peak=max(scores)
    p=[exp(s-peak) for s in scores]
    return tuple(v/sum(p) for v in p)

def feature_orders(xs):
    return tuple(tuple(sorted(range(len(xs)),key=lambda i:xs[i][j])) for j in range(len(xs[0])))

def stump(xs,residuals):
    return _stump(xs,residuals,feature_orders(xs))

def _stump(xs,residuals,orders):
    n=len(xs)
    total=sum(residuals)
    squares=sum(r*r for r in residuals)
    mean=total/n
    best=(0,None,mean,mean)
    loss=max(0.0,squares-total*total/n)
    for j,order in enumerate(orders):
        prefix=0.0
        for k in range(1,n):
            prefix+=residuals[order[k-1]]
            a,b=xs[order[k-1]][j],xs[order[k]][j]
            if a==b:
                continue
            rest=total-prefix
            error=max(0.0,squares-prefix*prefix/k-rest*rest/(n-k))
            if error<loss-1e-12*max(1.0,squares):
                loss,best=error,(j,(a+b)/2,prefix/k,rest/(n-k))
    return best

def apply_stump(s,x):
    j,cut,l,r=s
    return l if cut is None or x[j]<=cut else r

@dataclass(frozen=True)
class BoostingModel:
    classes: tuple
    stages: tuple
    rate: float
    def predict_proba(self,inputs):
        x=vector(inputs)
        scores=[0.0]*len(self.classes)
        for stage in self.stages:
            for k,s in enumerate(stage):
                scores[k]+=self.rate*apply_stump(s,x)
        return softmax(scores)
    def predict(self,inputs):
        p=self.predict_proba(inputs)
        return self.classes[max(range(len(p)),key=p.__getitem__)]

def fit_boosting(train,*,rounds=30,rate=0.2):
    if type(rounds) is not int or not 1<=rounds<=100 or not 0<rate<=1:
        raise ValueError("Invalid boosting settings")
    rows=[]
    for s in train:
        if len(rows)>=5000:
            raise ValueError("Experimental sample limit exceeded")
        rows.append((vector(s.inputs),validate_target(s.target)))
    classes=tuple(sorted({y for _,y in rows}))
    if len(classes)<2:
        raise ValueError("At least two classes required")
    xs=[x for x,_ in rows]
    orders=feature_orders(xs)
    scores=[[0.0]*len(classes) for _ in rows]
    stages=[]
    for _ in range(rounds):
        probs=[softmax(s) for s in scores]
        stage=tuple(_stump(xs,[(y==c)-p[k] for (_,y),p in zip(rows,probs)],orders) for k,c in enumerate(classes))
        stages.append(stage)
        for x,score in zip(xs,scores):
            for k,s in enumerate(stage):
                score[k]+=rate*apply_stump(s,x)
    return BoostingModel(classes,tuple(stages),rate)
