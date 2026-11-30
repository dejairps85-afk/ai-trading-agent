"""Chronological exploratory samples with paired baseline and liquidity inputs."""
from .research_joint_inputs import joint_inputs, FEATURES
from .research_labels import label_windows
from .research_split import chronological_split

def prepare_joint_samples(windows, *, horizon, threshold_ticks, validation_start,
                          test_start, embargo_ns=0):
    rows=[]
    identity=None
    for joint in windows:
        row=joint_inputs(joint)
        key=(row["symbol"],row["security_id"])
        if identity is not None and key!=identity:
            raise ValueError("Use one contract per experiment")
        identity=key
        rows.append(dict(row,end_ticks=joint["trade_window"].end_ticks))
    labeled=label_windows(rows,horizon=horizon,threshold_ticks=threshold_ticks)
    split=chronological_split(labeled,validation_start=validation_start,
                              test_start=test_start,embargo_ns=embargo_ns)
    result={}
    for name in ("train","validation","test"):
        items=getattr(split,name)
        pairs=[]
        for row in items:
            values=row["inputs"]
            if row["missing_features"]:
                continue
            pairs.append(dict(start_ns=row["start_ns"],end_ns=row["end_ns"],
                label_end_ns=row["label_end_ns"],baseline=values[:5],
                augmented=values,target=row["target_direction"]))
        if not pairs:
            raise ValueError("Empty complete-case partition")
        result[name]=dict(samples=tuple(pairs),excluded=len(items)-len(pairs))
    return dict(partitions=result,identity=identity,baseline_features=FEATURES[:5],
                augmented_features=FEATURES,purged=len(split.purged),
                mode="PAPER_ONLY",training_approved=False)
