"""Synthetic scaling measurements with repeated runs and medians."""
from statistics import median
from .research_model_profile import profile_models

def scaling_report(*,sizes=(50,200,500),queries=100,repeats=3):
    sizes=tuple(sizes)
    if not 1<=len(sizes)<=5 or any(type(n) is not int or not 3<=n<=500 for n in sizes) or len(set(sizes))!=len(sizes):
        raise ValueError("Invalid scaling sizes")
    if type(repeats) is not int or not 1<=repeats<=5:
        raise ValueError("Invalid repetition count")
    if type(queries) is not int or not 1<=queries<=1000:
        raise ValueError("Invalid query count")
    results=[]
    for n in sorted(sizes):
        runs=[profile_models(rows=n,queries=queries)["models"] for _ in range(repeats)]
        models={name:{key:median(r[name][key] for r in runs) for key in ("fit_seconds","predict_seconds")} for name in runs[0]}
        results.append(dict(rows=n,models=models))
    return dict(results=results,repeats=repeats,queries=queries,synthetic=True,training_approved=False,mode="PAPER_ONLY")

if __name__=="__main__":
    import json
    print(json.dumps(scaling_report(),indent=2))
