#!/usr/bin/env python3
"""Read-only Profit two-panel TSV -> frozen QF019 benchmark; research only.
No orders, no raw market data output. Input files remain local.
Manifest must attest verified column order, chart clock and closed-bar timing.
"""
import argparse
import csv
import hashlib
import io
import json
import re
from collections import Counter, defaultdict
from datetime import datetime, time, timedelta
from decimal import Decimal as D
from pathlib import Path
from zoneinfo import ZoneInfo

from qf019_temporal_exits import run, SPEC

ZONE = ZoneInfo("America/Sao_Paulo")
MIN = timedelta(minutes=1)
HEADER = ["Date", "Open", "High", "Low", "Close"]
COLS = ["F0", "F3", "Open", "eligibility"]


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def validate_manifest(m):
    for k in ("research_authorized", "clock_verified", "column_order_verified",
              "bar_open_timestamp_verified", "closed_bar_signals_verified",
              "observer_parity_verified"):
        require(m.get(k) is True, "missing attestation: " + k)
    for k in ("rights_reference", "verification_reference", "observer_revision",
              "indicator_header", "date_format", "encoding"):
        require(isinstance(m.get(k), str) and bool(m[k].strip()), "missing " + k)
    require(m.get("timezone") == ZONE.key, "verified Sao Paulo clock required")
    require(m.get("columns") == COLS, "invalid column order")
    require(type(m.get("synthetic")) is bool, "synthetic flag required")
    require(m.get("decimal") in (".", ","), "decimal convention required")
    asset = m.get("asset")
    require(asset in SPEC, "asset WIN/WDO required")
    require(isinstance(m.get("contract"), str) and
            re.fullmatch(asset + r"[FGHJKMNQUVXZ]\d{2}", m["contract"]),
            "one explicit expiry contract required")
    for k in ("price_sha256", "indicator_sha256"):
        require(isinstance(m.get(k), str) and re.fullmatch(r"[0-9a-f]{64}", m[k]),
                "invalid " + k)


def stamp(raw, fmt):
    t = datetime.strptime(raw.strip(), fmt)
    require(t.tzinfo is None and t.second == 0 and t.microsecond == 0,
            "expected verified local minute without offset")
    return t.replace(tzinfo=ZONE)


def number(raw, decimal):
    raw = raw.strip()
    sep = re.escape(decimal)
    require(re.fullmatch(r"[+-]?\d+(?:" + sep + r"\d+)?", raw),
            "invalid numeric cell or ambiguous separator")
    n = D(raw.replace(decimal, "."))
    require(n.is_finite(), "nonfinite cell")
    return n


def panel(data, m, kind):
    expect = HEADER if kind == "price" else ["Date"] + [m["indicator_header"]]*4
    rows = csv.reader(io.StringIO(data.decode(m["encoding"])), delimiter="\t")
    require(next(rows, None) == expect, kind + " header mismatch")
    out = {}
    tick = SPEC[m["asset"]][0]
    for row in rows:
        require(len(row) == 5, kind + " bad column count")
        t = stamp(row[0], m["date_format"])
        require(t not in out, kind + " duplicate minute")
        a,b,c,d = (number(x,m["decimal"]) for x in row[1:])
        if kind == "price":
            require(all(x > 0 and x % tick == 0 for x in (a,b,c,d)), "price off tick grid")
            require(c <= min(a,d) <= max(a,d) <= b, "invalid OHLC")
        else:
            require(a in (-1,0,1) and b in (0,a) and d in (0,1), "invalid signal or eligibility")
            require(c > 0 and c % tick == 0, "indicator open off grid")
            require(d == 1 or (a == 0 and b == 0), "ineligible nonzero signal")
        out[t] = (a,b,c,d)
    require(bool(out), kind + " empty")
    return out


def benchmark(price_bytes, indicator_bytes, m):
    validate_manifest(m)
    for key,data in (("price_sha256",price_bytes),("indicator_sha256",indicator_bytes)):
        require(hashlib.sha256(data).hexdigest() == m[key], key + " mismatch")
    p,i = panel(price_bytes,m,"price"),panel(indicator_bytes,m,"indicator")
    all_days = sorted({t.date() for t in set(p)|set(i)})
    excluded = {}
    coverage = {}
    rows = []
    for day in all_days:
        start = datetime.combine(day,time(9,15),ZONE)
        # Frozen benchmark permits exit at 14:00 open. Include that minute.
        expected = [start+k*MIN for k in range(286)]
        missing_p = sum(t not in p for t in expected)
        missing_i = sum(t not in i for t in expected)
        mismatch = sum(p[t][0] != i[t][2] for t in expected if t in p and t in i)
        if missing_p or missing_i or mismatch:
            excluded[str(day)] = {"missing_price":missing_p,"missing_indicator":missing_i,
                                  "open_mismatch":mismatch}
            continue
        elig = Counter(int(i[t][3]) for t in expected)
        coverage[str(day)] = {"eligible":elig[1],"ineligible":elig[0],
                              "base_nonzero":sum(i[t][0]!=0 for t in expected)}
        for t in expected:
            a,b,_,e = i[t]
            rows.append((t,m["asset"],p[t][0],int(a),int(b)))
    common = set(p)&set(i)
    report = {"synthetic":m["synthetic"],"contract":m["contract"],
              "observer_revision":m["observer_revision"],
              "price_sha256":m["price_sha256"],"indicator_sha256":m["indicator_sha256"],
              "price_rows":len(p),"indicator_rows":len(i),"matched_minutes":len(common),
              "price_only":len(set(p)-set(i)),"indicator_only":len(set(i)-set(p)),
              "open_mismatches_all":sum(p[t][0]!=i[t][2] for t in common),
              "included_sessions":len(coverage),"excluded_sessions":excluded,
              "coverage_by_session":coverage,"research_only":True,
              "order_permission":False,"promotion_approved":False,
              "attestations_independently_verified_by_tool":False,
              "limitations":["Complete aligned 09:15 through 14:00 sessions only; excluded sessions may bias results.",
                             "Ineligible zero signals are counted separately, not evidence of neutral eligible decisions.",
                             "Source attestations are supplied by operator, not proven by this tool.",
                             "Frozen benchmark is open-price markout, not executable fills."]}
    # A discrepancy anywhere indicates potential mapping issue; do not run.
    if report["open_mismatches_all"] or not rows or not any(v["eligible"] for v in coverage.values()):
        report["status"]="blocked"
        return report
    report["status"]="research_markouts"
    report["benchmark"]=run(rows)
    return report


def self_test():
    import unittest
    class Tests(unittest.TestCase):
        def fixture(self):
            p=["\t".join(HEADER)]
            i=["Date\tqf\tqf\tqf\tqf"]
            t=datetime(2026,12,11,9,15)
            for n in range(286):
                key=(t+n*MIN).strftime("%m/%d/%Y %H:%M")
                x=100000+5*n
                p.append(f"{key}\t{x}\t{x}\t{x}\t{x}")
                i.append(f"{key}\t{int(n==10)}\t{int(n==10)}\t{x}\t{int(n>=5)}")
            m={k:True for k in ("research_authorized","clock_verified","column_order_verified",
                 "bar_open_timestamp_verified","closed_bar_signals_verified","observer_parity_verified")}
            m.update(rights_reference="synthetic",verification_reference="fixture",
                     observer_revision="fixture",indicator_header="qf",date_format="%m/%d/%Y %H:%M",
                     encoding="utf-8",timezone=ZONE.key,columns=COLS,synthetic=True,decimal=".",
                     asset="WIN",contract="WINZ26")
            return p,i,m
        def go(self,p,i,m):
            pb,ib=("\n".join(x).encode() for x in (p,i))
            m.update(price_sha256=hashlib.sha256(pb).hexdigest(),indicator_sha256=hashlib.sha256(ib).hexdigest())
            return benchmark(pb,ib,m)
        def test_end_to_end(self):
            r=self.go(*self.fixture())
            self.assertEqual(r["included_sessions"],1)
            self.assertEqual(r["coverage_by_session"]["2026-12-11"]["ineligible"],5)
            self.assertEqual(r["benchmark"]["results"]["WIN"]["base_1m"]["scenarios"]["0"]["net_brl"],"0.00")
            self.assertFalse(r["order_permission"])
        def test_descending(self):
            p,i,m=self.fixture()
            self.assertEqual(self.go(p[:1]+p[:0:-1],i[:1]+i[:0:-1],m)["status"],"research_markouts")
        def test_missing(self):
            p,i,m=self.fixture()
            self.assertEqual(self.go(p,i[:-1],m)["status"],"blocked")
        def test_mismatch(self):
            p,i,m=self.fixture()
            i[1]=i[1].replace("100000","100005")
            self.assertEqual(self.go(p,i,m)["open_mismatches_all"],1)
            self.assertNotIn("benchmark",self.go(p,i,m))
        def test_duplicate(self):
            p,i,m=self.fixture()
            with self.assertRaises(ValueError): self.go(p+[p[-1]],i,m)
        def test_invalid(self):
            for bad in ("NaN","Infinity","100001"):
                p,i,m=self.fixture()
                p[1]=p[1].replace("100000",bad)
                with self.assertRaises(ValueError): self.go(p,i,m)
        def test_bad_signal(self):
            p,i,m=self.fixture()
            i[1]=i[1].replace("\t0\t0\t","\t1\t0\t",1)
            with self.assertRaises(ValueError): self.go(p,i,m)
        def test_missing_attestation(self):
            p,i,m=self.fixture()
            m["clock_verified"]=False
            with self.assertRaises(ValueError): self.go(p,i,m)
        def test_bad_header(self):
            p,i,m=self.fixture()
            p[0]="Date\tHigh\tOpen\tLow\tClose"
            with self.assertRaises(ValueError): self.go(p,i,m)
    return unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(Tests)).wasSuccessful()


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--self-test",action="store_true")
    ap.add_argument("--manifest",type=Path)
    args=ap.parse_args()
    if args.self_test:
        return 0 if self_test() else 1
    if not args.manifest:
        ap.error("--manifest required")
    m=json.loads(args.manifest.read_text(encoding="utf-8"))
    validate_manifest(m)
    report=benchmark(Path(m["price_path"]).read_bytes(),Path(m["indicator_path"]).read_bytes(),m)
    print(json.dumps(report,indent=2))
    return 0 if report["status"]=="research_markouts" else 2


if __name__=="__main__":
    raise SystemExit(main())
