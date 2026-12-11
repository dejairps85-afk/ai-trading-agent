"""Experimental supervised classifier with no external dependencies."""
from dataclasses import dataclass
from fractions import Fraction
from .research_baseline import validate_target, classification_metrics, evaluate_baseline
from .research_samples import FEATURES

def vector(values):
    if len(values)!=len(FEATURES) or any(type(v) not in (int,Fraction) for v in values):
        raise ValueError("Invalid feature vector")
    return tuple(map(Fraction,values))

@dataclass(frozen=True)
class CentroidModel:
    centers: tuple
    variances: tuple

    def predict(self,inputs):
        x=vector(inputs)
        return min(self.centers,key=lambda pair:sum((a-b)**2/v for a,b,v in zip(x,pair[1],self.variances) if v))[0]

def fit_centroid(train):
    groups={}
    rows=[]
    for sample in train:
        x=vector(sample.inputs)
        groups.setdefault(validate_target(sample.target),[]).append(x)
        rows.append(x)
    if len(groups)<2:
        raise ValueError("At least two training classes required")
    def mean(items):
        return tuple(sum(col)/len(items) for col in zip(*items))
    mu=mean(rows)
    variances=tuple(sum((x[j]-m)**2 for x in rows)/len(rows) for j,m in enumerate(mu))
    if not any(variances):
        raise ValueError("No varying training features")
    centers=tuple((c,mean(groups[c])) for c in (0,-1,1) if c in groups)
    return CentroidModel(centers,variances)

def compare_validation(train,validation):
    train,validation=tuple(train),tuple(validation)
    if not train or not validation or max(s.label_end_ns for s in train)>min(s.start_ns for s in validation):
        raise ValueError("Overlapping or empty partitions")
    model=fit_centroid(train)
    metrics=classification_metrics((s.target for s in validation),(model.predict(s.inputs) for s in validation))
    return dict(model=metrics,baseline=evaluate_baseline(train,validation),training_approved=False)
