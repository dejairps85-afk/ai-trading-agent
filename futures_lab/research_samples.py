"""Prepare experimental samples without exposing future targets as inputs."""
from dataclasses import dataclass
from fractions import Fraction
from .research_labels import label_windows
from .research_split import chronological_split

FEATURES=("buy","sell","unknown","delta","coverage","spread_ticks","imbalance","microprice_ticks")

@dataclass(frozen=True)
class Sample:
    symbol: str
    start_ns: int
    end_ns: int
    label_end_ns: int
    inputs: tuple
    target: int

def to_sample(row):
    values=[]
    for name in FEATURES:
        value=row[name]
        if name in ("coverage","imbalance","microprice_ticks"):
            if not isinstance(value,(list,tuple)) or len(value)!=2 or any(type(x) is not int for x in value) or value[1]<=0:
                raise ValueError("Invalid feature ratio")
            value=Fraction(*value)
        elif type(value) is not int:
            raise ValueError("Invalid integer feature")
        values.append(value)
    return Sample(row["symbol"],row["start_ns"],row["end_ns"],row["label_end_ns"],tuple(values),row["target_direction"])

def prepare_samples(rows, *, horizon, threshold_ticks, validation_start, test_start, embargo_ns=0):
    labeled=label_windows(rows,horizon=horizon,threshold_ticks=threshold_ticks)
    split=chronological_split(labeled,validation_start=validation_start,test_start=test_start,embargo_ns=embargo_ns)
    return {name:tuple(to_sample(row) for row in getattr(split,name)) for name in ("train","validation","test")}
