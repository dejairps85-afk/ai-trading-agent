"""Paired validation comparison; never access final test samples."""
from types import SimpleNamespace
from .research_benchmark import benchmark
from .research_ensemble import fit_ensemble
from .research_selective import selective_metrics
from .research_joint_inputs import FEATURES

def compare_joint_samples(prepared):
    if prepared.get("mode")!="PAPER_ONLY" or prepared.get("training_approved") is not False:
        raise ValueError("Exploratory samples required")
    if prepared["baseline_features"]!=FEATURES[:5] or prepared["augmented_features"]!=FEATURES:
        raise ValueError("Unexpected feature schema")
    symbol,sid=prepared["identity"]
    parts=prepared["partitions"]
    def adapt(name,variant):
        rows=parts[name]["samples"]
        if not 1<=len(rows)<=500:
            raise ValueError("Experimental capacity exceeded")
        result=[]
        for row in rows:
            baseline,augmented=row["baseline"],row["augmented"]
            if len(augmented)!=7 or len(baseline)!=5 or baseline!=augmented[:5] or any(v is None for v in augmented):
                raise ValueError("Unpaired or incomplete features")
            result.append(SimpleNamespace(symbol=symbol,start_ns=row["start_ns"],
                end_ns=row["end_ns"],label_end_ns=row["label_end_ns"],
                inputs=row[variant]+(0,)*(8-len(row[variant])),target=row["target"]))
        return tuple(result)
    results={}
    ensembles={}
    for variant in ("baseline","augmented"):
        train,validation=adapt("train",variant),adapt("validation",variant)
        results[variant]=benchmark(train,validation)
        model=fit_ensemble(train)
        ensembles[variant]=selective_metrics(tuple(s.target for s in validation),tuple(model.decide(s.inputs).direction for s in validation))
    baseline_scores=results["baseline"]["scores"]
    augmented_scores=results["augmented"]["scores"]
    if baseline_scores.keys()!=augmented_scores.keys():
        raise ValueError("Inconsistent benchmark methods")
    deltas={}
    for name,base in baseline_scores.items():
        extra=augmented_scores[name]
        if tuple(map(sum,base["confusion"]))!=tuple(map(sum,extra["confusion"])):
            raise ValueError("Inconsistent validation class counts")
        deltas[name]={metric:extra[metric]-base[metric]
                      for metric in ("accuracy","balanced_accuracy")}
    return dict(results=results,ensembles=ensembles,deltas=deltas,identity=(symbol,sid),final_test_used=False,
                model_input_width=8,padding="constant_zero",performance_evidence=False,training_approved=False,mode="PAPER_ONLY")
