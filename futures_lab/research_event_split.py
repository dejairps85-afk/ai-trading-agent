"""Purged event-order split for exploratory samples."""
from itertools import islice

def split_events(samples, *, train_percent=70):
    if type(train_percent) is not int or not 50<=train_percent<=90:
        raise ValueError("Invalid train percentage")
    rows=tuple(islice(samples,50001))
    if not 3<=len(rows)<=50000:
        raise ValueError("Invalid sample count")
    previous=-1
    for row in rows:
        start,end,label_end=(row[k] for k in ("start","end","label_end"))
        if any(type(v) is not int for v in (start,end,label_end)) or not 0<=start<end<label_end or start<=previous:
            raise ValueError("Invalid event boundaries")
        previous=start
    cut=len(rows)*train_percent//100
    boundary=rows[cut]["start"]
    train=tuple(r for r in rows[:cut] if r["label_end"]<=boundary)
    validation=rows[cut:]
    if not train or not validation:
        raise ValueError("Insufficient disjoint samples")
    return dict(train=train,validation=validation,purged=cut-len(train),
                boundary=boundary,purpose="EXPLORATORY_ONLY",
                training_approved=False,performance_evidence=False,mode="PAPER_ONLY")
