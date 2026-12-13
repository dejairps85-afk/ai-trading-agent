"""QF016B: regularized linear baseline vs RF, session embargo, matched frequency.
All results are historical markout proxies; no execution or promotion.
"""
import argparse
import json
import math
import random
from decimal import Decimal
from pathlib import Path
from profit_rf_pilot import scan
from profit_rf_multiday import CALENDAR, NOV, DEC, contracts
from qf016_cost_aware_rf import examples, summarize, POINT, FEE, SLIP_TICKS

def matched_mask(n, accepted, seed):
    if not 0 <= accepted <= n:
        raise ValueError("invalid matched count")
    ix = set(random.Random(seed).sample(range(n),accepted))
    return [i in ix for i in range(n)]

def evaluate(train,test,asset,tick,day):
    from sklearn.ensemble import RandomForestRegressor
    from sklearn.linear_model import Ridge
    from sklearn.preprocessing import StandardScaler
    from sklearn.pipeline import make_pipeline
    from sklearn.metrics import mean_absolute_error
    if min(len(train),len(test)) < 50:
        return {"status":"insufficient","train":len(train),"test":len(test)}
    y=[r[2] for r in train]
    z=[r[2] for r in test]
    tv=float(tick*POINT[asset])
    fee_extra=float(Decimal("1")-FEE[asset]) if asset=="WIN" else 0.0
    def metrics(mask):
        return {"primary":summarize(z,mask),
                "extra_one_tick":summarize(z,mask,tv),
                "extra_two_ticks":summarize(z,mask,2*tv),
                "conservative_fee":summarize(z,mask,fee_extra)}
    def score(pred):
        if not all(math.isfinite(p) for p in pred):
            raise ValueError("nonfinite prediction")
        out={"mae_brl":float(mean_absolute_error(z,pred))}
        for label,cut in (("positive_expected_net",0),("one_tick_margin",tv)):
            mask=[p>cut for p in pred]
            n=sum(mask)
            # Frequency-matched controls are descriptive, not deployable policies.
            # Fixed 10 seeds; never choose the best draw.
            rnd=[metrics(matched_mask(len(z),n,int(day.replace("-",""))*100+i)) for i in range(10)]
            out[label]={"selected":metrics(mask),"random_matched_runs":rnd,
                        "random_matched_mean_primary_brl":sum(r["primary"]["net_markout_brl"] for r in rnd)/10}
        return out
    result={"status":"trained","train":len(y),"test":len(z),
            "flat":metrics([False]*len(z)),"all_candidates":metrics([True]*len(z)),
            "constant":score([sum(y)/len(y)]*len(z))}
    for i,scope in enumerate(("mini","paired")):
        for model_name,model in (
            ("ridge",make_pipeline(StandardScaler(),Ridge(alpha=10.0))),
            ("rf",RandomForestRegressor(n_estimators=100,max_depth=4,min_samples_leaf=30,random_state=42,n_jobs=2))):
            model.fit([r[i] for r in train],y)
            result[scope+"_"+model_name]=score(model.predict([r[i] for r in test]))
    return result

def run(manifest):
    if type(manifest.get("synthetic")) is not bool:
        raise ValueError("synthetic flag required")
    ref = manifest.get("rights_reference")
    if (manifest.get("research_authorized") is not True or not isinstance(ref,str)
        or not ref.strip() or manifest.get("timezone")!="America/Sao_Paulo"):
        raise ValueError("research authorization/timezone required")
    if set(manifest["days"]) != set(NOV+DEC):
        raise ValueError("fixed 22 dates required")
    seen = set()
    for day,entries in manifest["days"].items():
        expected = {"INDZ26"}
        for asset,dates in CALENDAR.items():
            if day in dates:
                expected.update(contracts(asset,day)[:2])
        if set(entries) != expected:
            raise ValueError("contract inventory mismatch")
        for e in entries.values():
            if e["sha256"] in seen:
                raise ValueError("duplicate source hash")
            seen.add(e["sha256"])
    results = {}
    for asset,dates in CALENDAR.items():
        train,daily,audits = [],[],[]
        train_without_last = []
        for i,day in enumerate(dates):
            full,mini,tick = contracts(asset,day)
            e = manifest["days"][day]
            f,_,fc = scan(e[full],day,full,tick,100)
            m,p,mc = scan(e[mini],day,mini,tick,250)
            rows,cov = examples(f,m,p,asset,tick)
            audits.append({"day":day,"coverage":cov,"full_labels":fc,"mini_labels":mc,
                           "full_sha256":e[full]["sha256"],"mini_sha256":e[mini]["sha256"]})
            if i>=6:
                daily.append({"day":day,"training_dates":list(dates[:i-1]),"embargo_date":dates[i-1],
                              "evaluation":evaluate(train_without_last,rows,asset,tick,day)})
            train_without_last = train.copy()
            train.extend(rows)
        results[asset] = {"daily":daily,"audits":audits}
    return {"synthetic":manifest["synthetic"],"research_only":True,
            "independent_holdout":False,"complete_session_verified":False,
            "execution_pnl_available":False,"promotion_approved":False,"order_permission":False,
            "fee_brl":{k:str(v) for k,v in FEE.items()},"adverse_ticks_round_trip":SLIP_TICKS,
            "label":"signed second VWAP difference less assumed fees and slippage",
            "embargo":"one previous recorded session excluded",
            "minimum_training_sessions":5,
            "results":results}


if __name__ == "__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("manifest",type=Path)
    a=p.parse_args()
    print(json.dumps(run(json.loads(a.manifest.read_text(encoding="utf-8"))),indent=2))
