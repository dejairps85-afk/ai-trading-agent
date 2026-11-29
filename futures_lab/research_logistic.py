"""Offline softmax classifier; probabilities are not calibrated trading signals."""
from dataclasses import dataclass
from math import exp,sqrt,isfinite
from operator import mul
from .research_centroid import vector
from .research_baseline import validate_target

def probabilities(weights,x):
    logits=[sum(map(mul,w,x)) for w in weights]
    peak=max(logits)
    values=[exp(z-peak) for z in logits]
    total=sum(values)
    return tuple(v/total for v in values)

@dataclass(frozen=True)
class LogisticModel:
    classes: tuple
    means: tuple
    scales: tuple
    weights: tuple

    def predict_proba(self,inputs):
        x=tuple((float(v)-m)/s for v,m,s in zip(vector(inputs),self.means,self.scales))+(1.0,)
        if not all(map(isfinite,x)):
            raise ValueError("Nonfinite input")
        return probabilities(self.weights,x)

    def predict(self,inputs):
        p=self.predict_proba(inputs)
        return self.classes[max(range(len(p)),key=p.__getitem__)]

def fit_logistic(train,*,epochs=200,learning_rate=0.1,l2=0.01):
    if type(epochs) is not int or not 1<=epochs<=10000 or not 0<learning_rate<=1 or not 0<=l2<=1:
        raise ValueError("Invalid optimization settings")
    rows=[(tuple(map(float,vector(s.inputs))),validate_target(s.target)) for s in train]
    classes=tuple(sorted({y for _,y in rows}))
    if len(classes)<2:
        raise ValueError("At least two classes required")
    n=len(rows)
    means=tuple(sum(c)/n for c in zip(*(x for x,_ in rows)))
    scales=tuple(sqrt(sum((x[j]-m)**2 for x,_ in rows)/n) or 1.0 for j,m in enumerate(means))
    data=[(tuple((v-m)/s for v,m,s in zip(x,means,scales))+(1.0,),classes.index(y)) for x,y in rows]
    if not all(isfinite(v) for x,_ in data for v in x):
        raise ValueError("Nonfinite training data")
    d=len(means)+1
    weights=[[0.0]*d for _ in classes]
    for _ in range(epochs):
        grad=[[0.0]*d for _ in classes]
        for x,y in data:
            for k,p in enumerate(probabilities(weights,x)):
                error=p-(k==y)
                g=grad[k]
                for j,v in enumerate(x):
                    g[j]+=error*v
        for k,w in enumerate(weights):
            for j in range(d):
                w[j]-=learning_rate*(grad[k][j]/n+(l2*w[j] if j<d-1 else 0))
    return LogisticModel(classes,means,scales,tuple(map(tuple,weights)))
