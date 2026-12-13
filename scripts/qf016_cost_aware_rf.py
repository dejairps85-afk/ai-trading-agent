"""QF016: cost-aware RF regression on non-overlapping 10-second markouts.

Second-bucket VWAP is a price proxy, not executable fills. No broker, no orders,
no promotion, no claim of independent holdout. Reuses QF008 audited inventory.
"""
import argparse
import json
import math
from decimal import Decimal
from pathlib import Path

from profit_rf_pilot import END, scan
from profit_rf_multiday import CALENDAR, NOV, DEC, contracts
from profit_rf_confidence import base, history

POINT = {"WIN": Decimal("0.20"), "WDO": Decimal("10")}
FEE = {"WIN": Decimal("0.51"), "WDO": Decimal("2.40")}
SLIP_TICKS = 2  # one adverse tick per leg, explicitly a research assumption


def examples(full, mini, prices, asset, tick):
    rows = []
    coverage = dict(candidates=0, missing_full=0, missing_endpoint=0, overlap=0)
    last_exit = -1
    tick_value = tick*POINT[asset]
    cost = FEE[asset] + SLIP_TICKS*tick_value
    for k,a in sorted(mini.items()):
        d = a[0]-a[1]
        v = a[0]+a[1]
        entry, exit_ = k+11, k+21
        if v <= 0 or abs(d)*5 < v or exit_ >= END:
            continue
        coverage["candidates"] += 1
        b = full.get(k)
        if b is None or b[0]+b[1] <= 0:
            coverage["missing_full"] += 1
            continue
        # Reserve the window using only the signal, even if later prices are absent.
        # Never use future endpoint availability to choose the next candidate.
        if entry <= last_exit:
            coverage["overlap"] += 1
            continue
        last_exit = exit_
        if entry not in prices or exit_ not in prices:
            coverage["missing_endpoint"] += 1
            continue
        side = 1 if d > 0 else -1
        p,q = prices[entry]
        r,s = prices[exit_]
        if q <= 0 or s <= 0:
            raise ValueError("invalid endpoint volume")
        gross = Decimal(side)*(Decimal(r)/s-Decimal(p)/q)*tick_value
        x = base(a,side)+[side]+history(mini,k,side)
        y = x+base(b,side)+history(full,k,side)
        rows.append((x,y,float(gross-cost)))
    coverage["eligible"] = len(rows)
    return rows,coverage


def summarize(labels, selected, extra_cost=0.0):
    if len(labels) != len(selected):
        raise ValueError("unaligned mask")
    values = [v-extra_cost for v,yes in zip(labels,selected) if yes]
    if not all(math.isfinite(v) for v in values):
        raise ValueError("nonfinite outcome")
    gains = sum(v for v in values if v > 0)
    losses = -sum(v for v in values if v < 0)
    equity = peak = dd = 0.0
    for v in values:
        equity += v
        peak = max(peak,equity)
        dd = max(dd,peak-equity)
    return {"accepted":len(values),"eligible":len(labels),
            "coverage":len(values)/len(labels) if labels else None,
            "net_markout_brl":equity,"mean_brl":equity/len(values) if values else None,
            "positive":sum(v>0 for v in values),"negative":sum(v<0 for v in values),
            "zero":sum(v==0 for v in values),"markout_drawdown_brl":dd,
            "profit_factor_proxy":gains/losses if losses else None}


def evaluate(train,test,asset,tick):
    from sklearn.ensemble import RandomForestRegressor
    from sklearn.metrics import mean_absolute_error
    if min(len(train),len(test)) < 50:
        return {"status":"insufficient","train":len(train),"test":len(test)}
    y = [r[2] for r in train]
    z = [r[2] for r in test]
    tick_value = float(tick*POINT[asset])
    extra = float(Decimal("1")-FEE[asset]) if asset=="WIN" else 0.0
    def metrics(mask):
        return {"primary":summarize(z,mask),
                "extra_one_tick":summarize(z,mask,tick_value),
                "conservative_fee":summarize(z,mask,extra)}
    out = {"status":"trained","train":len(y),"test":len(z),
           "flat":metrics([False]*len(z)),"all_candidates":metrics([True]*len(z))}
    def score(pred):
        if not all(math.isfinite(p) for p in pred):
            raise ValueError("nonfinite prediction")
        return {"mae_brl":float(mean_absolute_error(z,pred)),
                "positive_expected_net":metrics([p>0 for p in pred]),
                "one_tick_margin":metrics([p>tick_value for p in pred])}
    out["constant"] = score([sum(y)/len(y)]*len(z))
    for i,name in enumerate(("mini_rf","paired_rf")):
        model = RandomForestRegressor(n_estimators=100,max_depth=4,
            min_samples_leaf=30,random_state=42,n_jobs=2)
        model.fit([r[i] for r in train],y)
        out[name] = score(model.predict([r[i] for r in test]))
    return out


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
        for i,day in enumerate(dates):
            full,mini,tick = contracts(asset,day)
            e = manifest["days"][day]
            f,_,fc = scan(e[full],day,full,tick,100)
            m,p,mc = scan(e[mini],day,mini,tick,250)
            rows,cov = examples(f,m,p,asset,tick)
            audits.append({"day":day,"coverage":cov,"full_labels":fc,"mini_labels":mc,
                           "full_sha256":e[full]["sha256"],"mini_sha256":e[mini]["sha256"]})
            if i>=5:
                daily.append({"day":day,"training_dates":list(dates[:i]),
                              "evaluation":evaluate(train,rows,asset,tick)})
            train.extend(rows)
        results[asset] = {"daily":daily,"audits":audits}
    return {"synthetic":manifest["synthetic"],"research_only":True,
            "independent_holdout":False,"complete_session_verified":False,
            "execution_pnl_available":False,"promotion_approved":False,"order_permission":False,
            "fee_brl":{k:str(v) for k,v in FEE.items()},"adverse_ticks_round_trip":SLIP_TICKS,
            "label":"signed second VWAP difference less assumed fees and slippage",
            "results":results}


if __name__ == "__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("manifest",type=Path)
    a=p.parse_args()
    print(json.dumps(run(json.loads(a.manifest.read_text(encoding="utf-8"))),indent=2))
