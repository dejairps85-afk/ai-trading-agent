"""Reproducible synthetic model profiling, not market performance."""
from time import perf_counter
from .research_samples import Sample
from .research_centroid import fit_centroid
from .research_logistic import fit_logistic
from .research_forest import fit_forest
from .research_boosting import fit_boosting
from .research_baseline import validate_target

def profile_models(*,rows=200,queries=100):
    if type(rows) is not int or type(queries) is not int or not 3<=rows<=500 or not 1<=queries<=1000:
        raise ValueError("Invalid profiling budget")
    train=tuple(Sample("WINZ26",i,i+1,i+2,tuple((i*(j+3)+j*j)%97 for j in range(8)),(-1,0,1)[i%3]) for i in range(rows))
    inputs=tuple(tuple((i*(j+5)+j)%101 for j in range(8)) for i in range(queries))
    output={}
    for name,fit in (("centroid",fit_centroid),("logistic",fit_logistic),("forest",fit_forest),("boosting",fit_boosting)):
        start=perf_counter()
        model=fit(train)
        fit_seconds=perf_counter()-start
        start=perf_counter()
        predictions=tuple(validate_target(model.predict(x)) for x in inputs)
        predict_seconds=perf_counter()-start
        output[name]=dict(fit_seconds=fit_seconds,predict_seconds=predict_seconds,prediction_count=len(predictions))
    return dict(models=output,rows=rows,queries=queries,synthetic=True,training_approved=False,mode="PAPER_ONLY")

if __name__=="__main__":
    import json
    print(json.dumps(profile_models(),indent=2))
