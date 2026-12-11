"""Synthetic-only end-to-end Profit flow response and paired-session summaries."""
from datetime import date
from decimal import Decimal
from pathlib import Path

from .profit_flow_pair import _manifest, _trades, _align
from .profit_flow_bridge import _decision_rows
from .profit_flow_response import measure_synthetic_flow_response


def run_synthetic_profit_study(full_dir, mini_dir, *, synthetic, seconds=10,
                               latency_seconds=1, mini_threshold=Decimal(".20"),
                               horizons=(5,10,30,60)):
    """Pin both manifests for all reads; verify source hashes on each scan.

    This is a research measurement, not a trading execution or price forecast.
    """
    if synthetic is not True:
        raise ValueError("synthetic fixtures only")
    fd, md = Path(full_dir), Path(mini_dir)
    f, m = _manifest(fd), _manifest(md)
    if f["session_date"] != m["session_date"]:
        raise ValueError("cannot mix sessions")
    day = date.fromisoformat(f["session_date"])
    full, mini = f["symbol"], m["symbol"]
    aligned = _align(_trades(fd,f),_trades(md,m),full=full,mini=mini,
                     day=day,seconds=seconds)
    pair = {"synthetic":True,"training_approved":False,"live_approved":False,
            "order_permission":False,"full_symbol":full,"mini_symbol":mini,
            "session_date":day,"seconds":seconds,"rows":aligned}
    flow = _decision_rows(pair,latency_seconds=latency_seconds,
                          mini_threshold=mini_threshold)
    response = measure_synthetic_flow_response(
        flow,_trades(md,m,include_price=True),synthetic=True,horizons=horizons)
    # Detect changes to manifest settings during the experiment as well.
    if _manifest(fd) != f or _manifest(md) != m:
        raise ValueError("manifest changed during experiment")
    return {**response,"full_symbol":full,"seconds":seconds,
            "latency_seconds":latency_seconds,"mini_threshold":mini_threshold,
            "source_artifact_sha256": {
                full:f["artifact_sha256"]["trades.parquet"],
                mini:m["artifact_sha256"]["trades.parquet"]},
            "flow_candidate_bins":flow["mini_eligible_bins"],
            "confirmed_candidate_bins":flow["full_confirmed_bins"]}


def summarize_synthetic_sessions(sessions, reports, *, synthetic):
    """Give each paired session equal weight, without treating bins as independent.

    Compare confirmed and nonconfirmed disjoint subsets on dates with
    observations in both. Also show confirmed versus all-mini on dates
    with both (nested groups; descriptive only). Retain absent candidates
    and missing price endpoints in coverage counts.
    """
    if synthetic is not True:
        raise ValueError("synthetic fixtures only")
    sessions = tuple(sessions)
    reports = tuple(reports)
    if (not sessions or any(type(d) is not date for d in sessions)
            or tuple(sorted(set(sessions))) != sessions
            or len(reports) != len(sessions)):
        raise ValueError("exact chronological session coverage required")
    def settings(r):
        return (r["symbol"],r["full_symbol"],r["seconds"],r["latency_seconds"],
                r["mini_threshold"],tuple(r["horizons"]))
    for day,r in zip(sessions,reports):
        if (r.get("synthetic") is not True or r.get("session_date") != day
                or any(r.get(k) is not False for k in
                       ("training_approved","promotion_approved","order_permission",
                        "execution_pnl_available"))):
            raise ValueError("unapproved synthetic session report required")
        if settings(r) != settings(reports[0]):
            raise ValueError("mixed contract or study settings")
    def mean(values):
        return sum(values,Decimal(0))/len(values) if values else None
    result = {}
    for h in reports[0]["horizons"]:
        daily = []
        for day,r in zip(sessions,reports):
            s = r["summary"][h]
            a,b,c = (s[k] for k in ("mini_only","full_confirmed","not_confirmed"))
            for key in ("candidates","observed","missing"):
                if a[key] != b[key]+c[key]:
                    raise ValueError("subset totals do not reconcile")
            for group in (a,b,c):
                if (any(type(group[k]) is not int or group[k]<0
                        for k in ("candidates","observed","missing"))
                        or group["observed"]+group["missing"] != group["candidates"]
                        or (group["mean_signed_ticks"] is None) != (group["observed"]==0)):
                    raise ValueError("invalid group coverage")
                v=group["mean_signed_ticks"]
                if v is not None and (not isinstance(v,Decimal) or not v.is_finite()):
                    raise ValueError("finite Decimal mean required")
            x,y,z = (g["mean_signed_ticks"] for g in (a,b,c))
            daily.append({"session_date":day,
                          "mini_candidates":a["candidates"],
                          "mini_observed":a["observed"],
                          "confirmed_candidates":b["candidates"],
                          "confirmed_observed":b["observed"],
                          "unconfirmed_candidates":c["candidates"],
                          "unconfirmed_observed":c["observed"],
                          "confirmed_minus_all_ticks":y-x if y is not None and x is not None else None,
                          "confirmed_minus_unconfirmed_ticks":y-z if y is not None and z is not None else None})
        def contrast(key):
            vals=[d[key] for d in daily if d[key] is not None]
            return {"paired_sessions":len(vals),"unpaired_sessions":len(daily)-len(vals),
                    "equal_session_mean_difference_ticks":mean(vals),
                    "positive_sessions":sum(v>0 for v in vals),
                    "negative_sessions":sum(v<0 for v in vals),
                    "tie_sessions":sum(v==0 for v in vals)}
        def coverage(prefix):
            n=sum(d[prefix+"_candidates"] for d in daily)
            k=sum(d[prefix+"_observed"] for d in daily)
            return {"candidates":n,"observed":k,"missing":n-k,
                    "coverage":Decimal(k)/n if n else None}
        result[h]={"daily":daily,"mini_only":coverage("mini"),
                   "full_confirmed":coverage("confirmed"),
                   "not_confirmed":coverage("unconfirmed"),
                   "confirmed_vs_all":contrast("confirmed_minus_all_ticks"),
                   "confirmed_vs_unconfirmed":contrast("confirmed_minus_unconfirmed_ticks")}
    return {"synthetic":True,"symbol":reports[0]["symbol"],"sessions":sessions,
            "summary":result,"independence_verified":False,
            "complete_session_verified":False,"execution_pnl_available":False,
            "training_approved":False,"promotion_approved":False,"order_permission":False}
