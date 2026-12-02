"""Offline research benchmark; no model deployment."""
import argparse
import hashlib
import json
from pathlib import Path
import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier, HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import balanced_accuracy_score, confusion_matrix
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

EXPECTED = "e3c7ac3ad0eebf909582a35828a7d78e1eec8bed83026a1dbdd042c5ff102315"

def prepare(path):
    if hashlib.sha256(path.read_bytes()).hexdigest() != EXPECTED:
        raise ValueError("Unexpected source hash")
    d = pd.read_parquet(path)
    d["time"] = pd.to_datetime(d["time"], errors="raise")
    if d.time.isna().any() or d.time.duplicated().any() or not d.time.is_monotonic_increasing:
        raise ValueError("Invalid or unordered timestamps")
    cols = ["open","high","low","close","tick_volume","spread","real_volume"]
    if not np.isfinite(d[cols].to_numpy()).all():
        raise ValueError("Nonfinite data")
    if ((d[cols[:4]] <= 0).any(axis=1) | (d[cols[4:]] < 0).any(axis=1) | (d.low > d[["open","close"]].min(axis=1)) | (d.high < d[["open","close"]].max(axis=1))).any():
        raise ValueError("Invalid OHLC or volume")
    d["session"] = d.time.dt.date
    g = d.groupby("session")
    d["r1"] = g.close.pct_change()
    d["r5"] = g.close.pct_change(5)
    d["range"] = (d.high-d.low)/d.close
    d["body"] = (d.close-d.open)/d.open
    d["volume"] = np.log1p(d.tick_volume)
    d["target_points"] = g.close.shift(-1)-g.open.shift(-1)
    consecutive = g.time.shift(-1)-d.time == pd.Timedelta(minutes=1)
    history = d.time-g.time.shift(5) == pd.Timedelta(minutes=5)
    return d.loc[consecutive & history].dropna(subset=["r1","r5","target_points"]).copy()

def benchmark(d, cost):
    features = ["r1","r5","range","body","volume"]
    days = sorted(d.session.unique())
    a,b = int(.6*len(days)),int(.8*len(days))
    if a < 10 or b <= a or b >= len(days):
        raise ValueError("Insufficient independent sessions")
    train = d[d.session.isin(days[:a])]
    validation = d[d.session.isin(days[a:b])]
    test = d[d.session.isin(days[b:])]
    y = np.sign(train.target_points).astype(int)
    models = {"logistic":make_pipeline(StandardScaler(),LogisticRegression(max_iter=1000)),
              "forest":RandomForestClassifier(n_estimators=100,max_depth=6,min_samples_leaf=30,random_state=42,n_jobs=2),
              "boosting":HistGradientBoostingClassifier(max_iter=100,max_leaf_nodes=15,random_state=42)}
    def metrics(frame,pred):
        actual = np.sign(frame.target_points.to_numpy())
        pnl = pred*frame.target_points.to_numpy()-cost*(pred!=0)
        equity = np.r_[0,np.cumsum(pnl)]
        gains = pnl[pnl>0].sum()
        losses = -pnl[pnl<0].sum()
        return dict(balanced_accuracy=float(balanced_accuracy_score(actual,pred)),confusion_matrix=confusion_matrix(actual,pred,labels=[-1,0,1]).tolist(),rows=len(frame),accuracy=float(np.mean(pred==actual)),trades=int(np.count_nonzero(pred)),net_points=float(pnl.sum()),max_drawdown_points=float(np.max(np.maximum.accumulate(equity)-equity)),profit_factor=float(gains/losses) if losses else None)
    result = {}
    majority = int(y.value_counts().index[0])
    for name,model in models.items():
        model.fit(train[features],y)
        def signals(frame, threshold):
            prob = model.predict_proba(frame[features])
            index = prob.argmax(axis=1)
            return np.where(prob.max(axis=1) >= threshold, model.classes_[index], 0)
        thresholds = [0.0, 0.5, 0.6, 0.7, 0.8, 1.01]
        chosen = max(thresholds, key=lambda t: (metrics(validation, signals(validation,t))["net_points"], t))
        result[name] = {"confidence_threshold":chosen}
        for k,frame in [("validation",validation),("test",test)]:
            pred = signals(frame,chosen)
            result[name][k] = metrics(frame,pred)
            result[name][k]["cost_sensitivity"] = {str(c):float((pred*frame.target_points.to_numpy()-c*(pred!=0)).sum()) for c in [0,0.5,1,2]}
    for name,value in [("flat",0),("majority",majority)]:
        result[name] = {k:metrics(f,np.full(len(f),value)) for k,f in [("validation",validation),("test",test)]}
    return dict(split_dates={"train":[str(days[0]),str(days[a-1])],"validation":[str(days[a]),str(days[b-1])],"test":[str(days[b]),str(days[-1])]},sessions=[a,b-a,len(days)-b],cost_points=cost,models=result,training_approved=False,live_approved=False)

if __name__ == "__main__":
    p=argparse.ArgumentParser()
    p.add_argument("path",type=Path)
    p.add_argument("--cost-points",type=float,default=1.0)
    p.add_argument("--research-license-confirmed",action="store_true")
    args=p.parse_args()
    if not args.research_license_confirmed:
        p.error("Confirm data-specific research rights before fitting")
    if not np.isfinite(args.cost_points) or args.cost_points < 0:
        p.error("Invalid cost")
    print(json.dumps(benchmark(prepare(args.path),args.cost_points),indent=2))
