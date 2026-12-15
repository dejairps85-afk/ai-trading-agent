"""Offline two-day Profit Trade RF pilot. No broker, model promotion or orders."""
import argparse
import csv
import hashlib
import json
import math
from collections import defaultdict
from datetime import date
from pathlib import Path
from decimal import Decimal

PAIRS = {"WIN": ("INDZ26", "WINZ26", Decimal(5)),
         "WDO": ("DOLF27", "WDOF27", Decimal("0.5"))}
DAYS = ("2026-12-09", "2026-12-10")
START, END = 9*3600+15*60, 14*3600
SIDES = ("Buyer", "Seller", "RLP", "Auction", "Cross Trade")


def digest(path):
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def scan(entry, day, symbol, tick, lot):
    path = Path(entry["path"])
    expected = entry["sha256"]
    if digest(path) != expected:
        raise ValueError("source hash mismatch")
    bins, prices = defaultdict(lambda: [0,0,0,0]), defaultdict(lambda: [0,0])
    counts = dict.fromkeys(SIDES, 0)
    prev = 86400
    with path.open(encoding="cp1252", newline="") as f:
        for sym,d,t,b,p,q,s,label in csv.reader(f,delimiter=";",strict=True):
            if sym != symbol or d != date.fromisoformat(day).strftime("%m/%d/%Y") or label not in SIDES:
                raise ValueError("unexpected source row")
            if len(t)!=8 or t[2]!=":" or t[5]!=":" or not (t[:2]+t[3:5]+t[6:]).isdigit():
                raise ValueError("invalid clock")
            h,m,sec = int(t[:2]),int(t[3:5]),int(t[6:])
            clock = h*3600+m*60+sec
            if h>23 or m>59 or sec>59 or clock>prev:
                raise ValueError("invalid or ascending clock")
            prev=clock
            price,qty=Decimal(p),int(q)
            if not price.is_finite() or price<=0 or price%tick or qty<=0 or not b.strip() or not s.strip():
                raise ValueError("invalid trade")
            counts[label]+=1
            if not START<=clock<END or label not in SIDES[:2]:
                continue
            j=int(label=="Seller")
            a=bins[clock-clock%10]; a[j]+=qty
            if qty>=lot: a[j+2]+=qty
            k=prices[clock]; k[0]+=int(price/tick)*qty; k[1]+=qty
    if sum(counts.values())!=entry["rows"] or digest(path)!=expected:
        raise ValueError("source count or hash mismatch")
    return bins,prices,counts


def examples(full,mini,prices):
    rows=[]; coverage={"mini_candidates":0,"missing_full":0,"missing_endpoint":0}
    for k,a in sorted(mini.items()):
        d=a[0]-a[1]; v=a[0]+a[1]
        if abs(d)*5<v: continue
        side=1 if d>0 else -1
        decision=k+11
        if decision+10>=END: continue
        coverage["mini_candidates"]+=1
        b=full.get(k)
        if b is None:
            coverage["missing_full"]+=1; continue
        if decision not in prices or decision+10 not in prices:
            coverage["missing_endpoint"]+=1; continue
        def features(x):
            total=x[0]+x[1]
            return [side*(x[0]-x[1])/total,math.log1p(total),side*(x[2]-x[3])/total]
        p,q=prices[decision]; r,s=prices[decision+10]
        label=int(side*(r*q-p*s)>0)
        x=features(a)+[side]; y=x+features(b)
        rows.append((x,y,label))
    coverage["usable"]=len(rows)
    return rows,coverage


def fit_evaluate(train,test):
    from sklearn.ensemble import RandomForestClassifier
    from sklearn.metrics import brier_score_loss, accuracy_score, log_loss
    if min(len(train),len(test))<50 or len({r[2] for r in train})!=2:
        return {"status":"insufficient_sample_or_train_classes","train":len(train),"test":len(test)}
    y=[r[2] for r in train]; z=[r[2] for r in test]
    def score(p):
        return {"brier":float(brier_score_loss(z,p)),"log_loss":float(log_loss(z,p,labels=[0,1])),
                "accuracy":float(accuracy_score(z,[int(v>=.5) for v in p]))}
    out={"status":"trained","train":len(train),"test":len(test),"train_positive":sum(y),"test_positive":sum(z),
         "constant_baseline":score([sum(y)/len(y)]*len(z))}
    for idx,name in enumerate(("mini_only","full_and_mini")):
        model=RandomForestClassifier(n_estimators=100,max_depth=4,min_samples_leaf=30,random_state=42,n_jobs=2)
        model.fit([r[idx] for r in train],y)
        p=model.predict_proba([r[idx] for r in test])[:,1]
        out[name]=score(p)
    return out


def run(manifest):
    synthetic=manifest.get("synthetic")
    if type(synthetic) is not bool or (not synthetic and (manifest.get("research_authorized") is not True
            or not str(manifest.get("rights_reference","")).strip() or manifest.get("timezone")!="America/Sao_Paulo")):
        raise ValueError("real-source review and timezone reference required")
    if set(manifest["days"])!=set(DAYS): raise ValueError("exact two audited dates required")
    results={}
    for asset,(full,mini,tick) in PAIRS.items():
        datasets=[]; audits=[]
        for day in DAYS:
            entries=manifest["days"][day]
            if set(entries)!={p for f,m,_ in PAIRS.values() for p in (f,m)}:
                raise ValueError("four exact contract sources required")
            f,_,fc=scan(entries[full],day,full,tick,100)
            m,p,mc=scan(entries[mini],day,mini,tick,250)
            rows,cov=examples(f,m,p); datasets.append(rows)
            audits.append({"day":day,"coverage":cov,"full_labels":fc,"mini_labels":mc,
                           "full_sha256":entries[full]["sha256"],"mini_sha256":entries[mini]["sha256"]})
        results[asset]={"audits":audits,"evaluation":fit_evaluate(*datasets)}
    return {"synthetic":synthetic,"research_only":True,"train_day":DAYS[0],"evaluation_day":DAYS[1],
            "independent_holdout":False,"training_scope":"exploratory classifier; no saved weights",
            "execution_pnl_available":False,"promotion_approved":False,"order_permission":False,"results":results}


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest",type=Path)
    args=parser.parse_args()
    print(json.dumps(run(json.loads(args.manifest.read_text(encoding="utf-8"))),indent=2))
