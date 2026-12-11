"""Session-balanced research evidence for a frozen market-response pattern.

The lower bound uses Hoeffding on daily win fractions in [0,1], conditional
on days with occurrences and assuming independent sessions. A family-wise
Bonferroni correction is applied across the predeclared number of hypotheses.
Verified metadata is supplied by an external provenance audit; this function
cannot establish independence itself. Never authorizes orders.
"""
from datetime import date
from math import log,sqrt
import re

def summarize_pattern(sessions, *, pattern, discovery_dates, hypotheses):
    if type(hypotheses) is not int or hypotheses<2:raise ValueError("Predeclared hypothesis count required")
    if not isinstance(pattern,(list,tuple)) or len(pattern)!=3:raise ValueError("Frozen conditional pattern required")
    seen=set()
    digests=set()
    active=[]
    daily=[]
    total=0
    for session in sessions:
        day=session["date"]
        if date.fromisoformat(day).isoformat()!=day or day in seen or day in discovery_dates:
            raise ValueError("Invalid or reused session")
        digest=session["sha256"]
        if not re.fullmatch(r"[0-9a-f]{64}",digest) or digest in digests:
            raise ValueError("Invalid or reused source digest")
        if session.get("independent_session_verified") is not True or session.get("frozen_settings_verified") is not True:
            raise ValueError("Session evidence not verified")
        seen.add(day);digests.add(digest)
        last=None
        selected=[]
        for row in session["observations"]:
            start,signal,entry,end=(row[k] for k in ("start_packet","signal_packet","entry_packet","exit_packet"))
            if any(type(p) is not int for p in (start,signal,entry,end)) or not start<=signal<entry<end or (last is not None and start<=last):
                raise ValueError("Overlapping or invalid observation")
            last=end
            if (row["pattern"],row["flow"],row["depth"])!=tuple(pattern):continue
            if any(type(row[k]) is not int for k in ("buy_stress_net_brl","sell_stress_net_brl")):
                raise ValueError("Invalid stress outcome")
            selected.append(row)
        n=len(selected)
        total+=n
        d=dict(date=day,n=n)
        for side in ("buy","sell"):
            values=[r[side+"_stress_net_brl"] for r in selected]
            d[side+"_wins"]=sum(v>0 for v in values)
            d[side+"_net_brl"]=sum(values)
            d[side+"_win_fraction"]=d[side+"_wins"]/n if n else None
            d[side+"_mean_brl"]=d[side+"_net_brl"]/n if n else None
        daily.append(d)
        if n:active.append(d)
    m=len(active)
    result=dict(pattern=list(pattern),n=total,independent_sessions=m,reviewed_sessions=len(seen),
                sessions_without_occurrences=len(seen)-m,independent_sessions_verified=bool(seen),
                hypotheses=hypotheses,confidence_method="session_balanced_hoeffding_bonferroni",
                independence_assumed_not_proven=True,daily=daily,training_approved=False,live_approved=False)
    for side in ("buy","sell"):
        rate=sum(d[side+"_win_fraction"] for d in active)/m if m else None
        result[side+"_stress_positive"]=sum(d[side+"_wins"] for d in active)
        result[side+"_stress_win_lower_session_aware"]=max(0,rate-sqrt(log(hypotheses/0.05)/(2*m))) if m else None
        result[side+"_stress_mean_brl"]=sum(d[side+"_mean_brl"] for d in active)/m if m else None
        result[side+"_stress_pooled_mean_brl"]=sum(d[side+"_net_brl"] for d in active)/total if total else None
    return result
