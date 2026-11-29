"""Experimental softmax gradient boosting with regression stumps."""
from dataclasses import dataclass
from .research_centroid import vector
from .research_baseline import validate_target
from math import exp

def softmax(scores):
    peak=max(scores)
    p=[exp(s-peak) for s in scores]
    return tuple(v/sum(p) for v in p)

def stump(xs,residuals):
    mean=sum(residuals)/len(xs)
    best=(0,None,mean,mean)
    loss=sum((r-mean)**2 for r in residuals)
    for j in range(len(xs[0])):
        values=sorted({x[j] for x in xs})
        for a,b in zip(values,values[1:]):
            cut=(a+b)/2
            left=[r for x,r in zip(xs,residuals) if x[j]<=cut]
            right=[r for x,r in zip(xs,residuals) if x[j]>cut]
            l,r=sum(left)/len(left),sum(right)/len(right)
            error=sum((v-l)**2 for v in left)+sum((v-r)**2 for v in right)
            if error<loss:
                loss,best=error,(j,cut,l,r)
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
        if len(rows)>=500:
            raise ValueError("Experimental sample limit exceeded")
        rows.append((vector(s.inputs),validate_target(s.target)))
    classes=tuple(sorted({y for _,y in rows}))
    if len(classes)<2:
        raise ValueError("At least two classes required")
    xs=[x for x,_ in rows]
    scores=[[0.0]*len(classes) for _ in rows]
    stages=[]
    for _ in range(rounds):
        probs=[softmax(s) for s in scores]
        stage=tuple(stump(xs,[(y==c)-p[k] for (_,y),p in zip(rows,probs)]) for k,c in enumerate(classes))
        stages.append(stage)
        for x,score in zip(xs,scores):
            for k,s in enumerate(stage):
                score[k]+=rate*apply_stump(s,x)
    return BoostingModel(classes,tuple(stages),rate)
