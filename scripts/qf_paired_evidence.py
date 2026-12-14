"""Research evidence calculator for QF C1 ADX paired reports.
No training, no market orders, no automatic promotion. Circular paired
session bootstrap is descriptive and conditional on available sessions.
"""
import argparse
from datetime import date
from decimal import Decimal
import json
from pathlib import Path
import random
import unittest

SEED = 190513
REPLICATES = 10000
BLOCK = 5
MIN_SESSIONS = 20


def amount(x):
    if isinstance(x, bool):
        raise ValueError("boolean is not an amount")
    y = Decimal(str(x))
    if not y.is_finite():
        raise ValueError("nonfinite amount")
    return y


def quantile(sorted_values, p):
    index = (len(sorted_values)-1)*p
    lo = int(index)
    hi = min(lo+1,len(sorted_values)-1)
    return sorted_values[lo]+(sorted_values[hi]-sorted_values[lo])*(index-lo)


def paired_intervals(control, candidate, *, seed=SEED, replicates=REPLICATES, block=BLOCK):
    n = len(control)
    if n != len(candidate) or not n or not 1 <= block <= n or replicates < 100:
        raise ValueError("invalid paired bootstrap dimensions")
    if any(not amount(x).is_finite() for x in (*control,*candidate)):
        raise ValueError("invalid observations")
    c,a = list(map(float,control)),list(map(float,candidate))
    rng = random.Random(seed)
    draws = [[],[],[]]
    for _ in range(replicates):
        idx=[]
        while len(idx)<n:
            start=rng.randrange(n)
            idx.extend((start+k)%n for k in range(block))
        idx=idx[:n]
        x=sum(c[i] for i in idx)/n
        y=sum(a[i] for i in idx)/n
        draws[0].append(x)
        draws[1].append(y)
        draws[2].append(sum(a[i]-c[i] for i in idx)/n)
    return {name:[quantile(sorted(v),.025),quantile(sorted(v),.975)]
            for name,v in zip(("control_mean","candidate_mean","paired_delta_mean"),draws)}


def analyze(report):
    if report.get("mode")!="PAPER_RESEARCH_ONLY":
        raise ValueError("require research report")
    sessions=report["sessions"]
    if not sessions or sessions!=sorted(set(sessions)):
        raise ValueError("sessions must be unique and ordered")
    for s in sessions:
        if date.fromisoformat(s).isoformat()!=s:
            raise ValueError("noncanonical session")
    if set(sessions)&set(report.get("excluded_sessions",[])):
        raise ValueError("overlapping exclusions")
    arms=[]
    for name in ("common_control","adx_gt22"):
        arm=report[name]
        if set(arm["daily_net_brl"])!=set(sessions):
            raise ValueError("unequal session coverage")
        daily=[amount(arm["daily_net_brl"][s]) for s in sessions]
        n=arm["trades"]
        if type(n) is not int or n<0:
            raise ValueError("invalid trade count")
        net=amount(arm["net_brl"])
        fees=amount(arm["fees_brl"])
        if fees!=Decimal("0.51")*n or net!=sum(daily) or net!=amount(arm["gross_brl"])-fees:
            raise ValueError("accounting mismatch")
        if net-n!=amount(arm["stress_extra_1_tick_brl"]) or net-2*n!=amount(arm["stress_extra_2_ticks_brl"]):
            raise ValueError("stress mismatch")
        if n==0 and any(daily):
            raise ValueError("profit without trades")
        dd=amount(arm["drawdown_brl"])
        if dd<0:
            raise ValueError("invalid drawdown")
        arms.append((daily,net,n,dd))
    c,a=arms
    delta=[y-x for x,y in zip(c[0],a[0])]
    if set(report["paired_session_delta_brl"])!=set(sessions) or any(amount(report["paired_session_delta_brl"][s])!=v for s,v in zip(sessions,delta)):
        raise ValueError("paired delta mismatch")
    n=len(sessions)
    checks={
        "minimum_20_sessions":n>=MIN_SESSIONS,
        "candidate_traded":a[2]>0,
        "positive_candidate_net":a[1]>0,
        "positive_paired_delta":a[1]>c[1],
        "positive_extra_1_tick":a[1]-a[2]>0,
        "positive_extra_2_ticks":a[1]-2*a[2]>0,
        "no_higher_realized_drawdown":a[3]<=c[3],
    }
    intervals=None
    if n>=BLOCK:
        intervals=paired_intervals(c[0],a[0])
    checks["paired_delta_lower_95_positive"]=intervals is not None and intervals["paired_delta_mean"][0]>0
    return {"mode":"RESEARCH_EVIDENCE_ONLY","sessions":n,
            "control_trades":c[2],"candidate_trades":a[2],
            "paired_total_delta_brl":str(a[1]-c[1]),
            "candidate_positive_sessions":sum(x>0 for x in a[0]),
            "candidate_negative_sessions":sum(x<0 for x in a[0]),
            "candidate_worst_session_brl":str(min(a[0])),
            "candidate_extra_2_ticks_brl":str(a[1]-2*a[2]),
            "bootstrap":{"seed":SEED,"replicates":REPLICATES,"block_sessions":BLOCK,"intervals_95_brl_per_session":intervals},
            "research_checks":checks,"all_research_checks_met":all(checks.values()),
            "live_approved":False,
            "limitations":["Descriptive paired circular bootstrap; not proof of independence or future profitability.",
                           "Additional tick stress is accounting with unchanged fills.",
                           "Session novelty, provenance and native ADX parity require independent audit.",
                           "Exploratory criteria must be frozen before future data; no automatic promotion."]}


class Tests(unittest.TestCase):
    def fixture(self,n=20,c="0",a="3"):
        from datetime import timedelta
        sessions=[(date(2027,1,1)+timedelta(days=i)).isoformat() for i in range(n)]
        def arm(v):
            total=amount(v)*n
            fees=Decimal(".51")*n
            return {"daily_net_brl":dict.fromkeys(sessions,v),"trades":n,
                    "net_brl":str(total),"gross_brl":str(total+fees),"fees_brl":str(fees),
                    "drawdown_brl":"0","stress_extra_1_tick_brl":str(total-n),
                    "stress_extra_2_ticks_brl":str(total-2*n)}
        return {"mode":"PAPER_RESEARCH_ONLY","sessions":sessions,"excluded_sessions":[],
                "common_control":arm(c),"adx_gt22":arm(a),
                "paired_session_delta_brl":dict.fromkeys(sessions,str(amount(a)-amount(c)))}

    def test_positive_fixture_never_live_approved(self):
        r=analyze(self.fixture())
        self.assertTrue(r["all_research_checks_met"])
        self.assertFalse(r["live_approved"])
        self.assertEqual(r["bootstrap"]["intervals_95_brl_per_session"]["paired_delta_mean"],[3,3])

    def test_five_session_sample_not_enough(self):
        r=analyze(self.fixture(5))
        self.assertFalse(r["all_research_checks_met"])
        self.assertFalse(r["research_checks"]["minimum_20_sessions"])

    def test_stress_and_zero_delta_fail(self):
        r=analyze(self.fixture(20,c="1",a="1"))
        self.assertFalse(r["research_checks"]["positive_extra_2_ticks"])
        self.assertFalse(r["research_checks"]["paired_delta_lower_95_positive"])

    def test_accounting_mismatch(self):
        f=self.fixture()
        f["adx_gt22"]["fees_brl"]="0"
        with self.assertRaises(ValueError): analyze(f)

    def test_coverage_mismatch(self):
        f=self.fixture()
        f["adx_gt22"]["daily_net_brl"].pop(f["sessions"][0])
        with self.assertRaises(ValueError): analyze(f)

    def test_stress_mismatch_and_nonfinite(self):
        for bad in ("NaN","-1"):
            f=self.fixture()
            f["adx_gt22"]["stress_extra_2_ticks_brl"]=bad
            with self.assertRaises(ValueError): analyze(f)

    def test_pairing_and_determinism(self):
        a=[1,4,-1,2,3,2]
        b=[x+2 for x in a]
        r=paired_intervals(a,b,replicates=500)
        self.assertEqual(r,paired_intervals(a,b,replicates=500))
        self.assertEqual(r["paired_delta_mean"],[2,2])


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--report")
    p.add_argument("--self-test",action="store_true")
    args=p.parse_args()
    if args.self_test:
        unittest.main(argv=["self-test"],verbosity=2)
    elif args.report:
        print(json.dumps(analyze(json.loads(Path(args.report).read_text(encoding="utf-8"))),indent=2))
    else:
        p.error("provide --report or --self-test")
