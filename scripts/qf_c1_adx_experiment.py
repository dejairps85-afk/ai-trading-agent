"""Research only. C1 F0, 5 minute max hold, with/without closed M5 ADX >22.
Uses original broker and the verified TSV driver; no live routing.
Synthetic tests are software tests, not evidence of profitability.
"""
import argparse
import hashlib
import json
from collections import Counter, defaultdict
from dataclasses import replace
from datetime import datetime, time, timedelta
from decimal import Decimal
from pathlib import Path
import unittest

import qf_paper_historical_driver as d
from qf019_regime_probe import Bar, closed_regimes, regime_at_m1_close, ZONE

ONE = timedelta(minutes=1)
CUTOFF = time(13, 45)


def split_events(events, readings, excluded):
    """Preserve all observations for exits; mask only entry opportunities.
    Common control and ADX treatment both omit unavailable regime readings.
    A decision on closed M1 at T is evaluated at the next observed open T.
    """
    control, candidate, counts = [], [], Counter()
    for e in events:
        c = a = e
        if e.side:
            day = e.at.date().isoformat()
            if day in excluded:
                reason = "excluded_session"
            elif e.eligible is not True or e.signal_at is None:
                reason = "ineligible"
            elif e.at != e.signal_at + ONE or e.signal_at.date() != e.at.date():
                reason = "nonconsecutive"
            elif not (time(9,15) <= e.signal_at.time() and e.at.time() <= CUTOFF):
                reason = "outside_window"
            else:
                _, passed = regime_at_m1_close(readings.get(day, {}), decision_close=e.at)
                reason = "unavailable" if passed is None else ("pass" if passed else "reject")
            counts[reason] += 1
            if reason not in ("pass", "reject"):
                c = replace(e, side=0)
            if reason != "pass":
                a = replace(e, side=0)
        control.append(c)
        candidate.append(a)
    return tuple(control), tuple(candidate), dict(counts)


def readings_from_price(price_data):
    """Only invoke after the driver's strict panel and hash validation."""
    _, rows, _ = d._parse_panel(price_data, "precos")
    by_day = defaultdict(list)
    for row in rows:
        at = d._parse_ts(row[0], "%m/%d/%Y %H:%M")
        vals = [float(Decimal(x)) for x in row[1:]]
        by_day[at.date()].append(Bar(at, *vals))
    out = {}
    for day, bars in sorted(by_day.items()):
        end = datetime.combine(day, time(14), ZONE)
        out[day.isoformat()] = {t: (value, passed) for t, value, passed in
                               closed_regimes(sorted(bars, key=lambda b: b.start), asof=end)}
    return out


def summarize(report, sessions):
    exits = [f for f in report["fills"] if f["kind"] == "exit"]
    daily = {day: Decimal(0) for day in sessions}
    equity = peak = dd = Decimal(0)
    for f in exits:
        pnl = Decimal(f["net_brl"])
        day = datetime.fromisoformat(f["at"]).astimezone(ZONE).date().isoformat()
        if day not in daily:
            raise ValueError("exit outside included sessions")
        daily[day] += pnl
        equity += pnl
        peak = max(peak, equity)
        dd = max(dd, peak-equity)
    n = len(exits)
    if equity != Decimal(report["net_brl"]):
        raise ValueError("ledger mismatch")
    if n != report["orders_accepted"]:
        raise ValueError("unclosed or unmatched entry")
    if not report["reconciled"] or report["open_positions"] or report["roll_failures"] or report["on_tick_failures"] or report["missing_contemporaneous_price"]:
        raise ValueError("execution reconciliation failed")
    if any(not (time(9,15) <= datetime.fromisoformat(f["at"]).astimezone(ZONE).time() <= (CUTOFF if f["kind"] == "entry" else time(14))) for f in report["fills"]):
        raise ValueError("fill outside window")
    return {"trades": n, "net_brl": str(equity), "gross_brl": report["gross_brl"],
            "fees_brl": report["costs_brl"], "drawdown_brl": str(dd),
            "stress_extra_1_tick_brl": str(equity-n),
            "stress_extra_2_ticks_brl": str(equity-2*n),
            "daily_net_brl": {k: str(v) for k,v in daily.items()},
            "rejections": report["rejections"]}


def run(price, signals, *, contract, expected_price_sha, expected_signal_sha):
    if not expected_price_sha or not expected_signal_sha:
        raise ValueError("both independently verified hashes required")
    cfg = replace(d.FrozenConfig(), contract=contract, signal_column="F0",
                  max_hold_minutes=5, expected_minutes_per_session=286,
                  expected_price_sha256=expected_price_sha,
                  expected_signal_sha256=expected_signal_sha)
    policy = replace(d.Policy(version=cfg.policy_version), entry_end=CUTOFF)
    data = d.parse_tsv_panels(price, signals, config=cfg, policy=policy)
    if not data.manifest_verified:
        raise ValueError("unverified source")
    excluded = sorted(day for day,m in data.session_meta.items() if m["excluded"])
    sessions = sorted(set(data.session_meta)-set(excluded))
    if not sessions:
        raise ValueError("no complete session")
    readings = readings_from_price(price)
    control, candidate, counts = split_events(data.events, readings, set(excluded))
    if counts.get("pass",0)+counts.get("reject",0) == 0:
        raise ValueError("no common eligible opportunities")
    hashes = {"price_tsv_sha256": data.price_sha256, "signal_tsv_sha256": data.signal_sha256}
    result = {}
    for label, events in (("common_control",control),("adx_gt22",candidate)):
        config = replace(cfg, experiment_id="QF-C1-ADX", config_version="qf-c1-"+label)
        report = d.run_historical(events, config=config, policy=policy,
                  require_original_broker=True, session_meta=data.session_meta,
                  source_hashes=hashes)
        result[label] = summarize(report, sessions)
        result[label]["config_fingerprint"] = report["config_fingerprint"]
    delta = {s: str(Decimal(result["adx_gt22"]["daily_net_brl"][s])-
                    Decimal(result["common_control"]["daily_net_brl"][s])) for s in sessions}
    return {"mode":"PAPER_RESEARCH_ONLY", "contract":contract, "sessions":sessions,
            "excluded_sessions":excluded,"source_hashes":hashes,
            "experiment_code_sha256":hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
            "adx_code_sha256":hashlib.sha256(Path(__file__).with_name("qf019_regime_probe.py").read_bytes()).hexdigest(),
            "opportunities":counts, "paired_session_delta_brl":delta,
            "limitation":"M1 opens only; control restricted to common ADX coverage; no native ADX parity established",
            **result}


class Tests(unittest.TestCase):
    def setUp(self):
        self.t = datetime(2026,12,14,11,35,tzinfo=ZONE)
        self.day = self.t.date().isoformat()

    def event(self, minutes=0, **kwargs):
        at = self.t+minutes*ONE
        return replace(d.HistoricalEvent(at=at, price_ticks=34000, side=1,
                   contract="WINZ26", eligible=True, signal_at=at-ONE), **kwargs)

    def test_common_coverage_and_exits_preserved(self):
        es = [self.event(-1), self.event(), self.event(5), self.event(10)]
        c,a,n = split_events(es,{self.day:{self.t:(25,True),self.t+5*ONE:(20,False)}},set())
        self.assertEqual([e.side for e in c],[0,1,1,0])
        self.assertEqual([e.side for e in a],[0,1,0,0])
        self.assertEqual(n,{"unavailable":2,"pass":1,"reject":1})
        self.assertEqual([e.price_ticks for e in a],[e.price_ticks for e in es])
        self.assertEqual([e.at for e in a],[e.at for e in es])

    def test_ineligible_gap_exclusion(self):
        es = [self.event(eligible=False),self.event(signal_at=self.t-2*ONE)]
        c,a,n=split_events(es,{},set())
        self.assertEqual(n,{"ineligible":1,"nonconsecutive":1})
        self.assertFalse(any(e.side for e in c+a))
        self.assertEqual(split_events(es,{}, {self.day})[2],{"excluded_session":2})

    def test_future_cannot_change_prior_decision(self):
        start=datetime(2026,12,14,9,15,tzinfo=ZONE)
        bars=[Bar(start+i*ONE,100+i,102+i,98+i,101+i) for i in range(285)]
        def readings(rows):
            return {t:(v,p) for t,v,p in closed_regimes(rows,asof=start+285*ONE)}
        modified=[replace(b,high=b.high+1000) if b.start>=self.t else b for b in bars]
        a=split_events([self.event()],{self.day:readings(bars)},set())
        b=split_events([self.event()],{self.day:readings(modified)},set())
        self.assertEqual(a,b)
        self.assertEqual(a[1][0].side,1)

    def test_missing_bucket_no_stale_gate(self):
        es=[self.event(5)]
        c,a,n=split_events(es,{self.day:{self.t:(25,True)}},set())
        self.assertEqual(n,{"unavailable":1})
        self.assertEqual(c[0].side,0)
        self.assertEqual(a[0].side,0)

    def test_real_driver_synthetic_end_to_end(self):
        start=datetime(2026,12,14,9,15,tzinfo=ZONE)
        p=["Date\tOpen\tHigh\tLow\tClose"]
        s=["Date\tStudy\tStudy\tStudy\tStudy"]
        for i in range(286):
            ts=(start+i*ONE).strftime("%m/%d/%Y %H:%M")
            x=170000+5*i
            p.append(f"{ts}\t{x}\t{x+5}\t{x-5}\t{x}")
            s.append(f"{ts}\t1\t0\t{x}\t1.00")
        p=("\n".join(p)+"\n").encode()
        s=("\n".join(s)+"\n").encode()
        hashes=[hashlib.sha256(x).hexdigest() for x in (p,s)]
        r=run(p,s,contract="WINZ26",expected_price_sha=hashes[0],expected_signal_sha=hashes[1])
        self.assertGreater(r["common_control"]["trades"],0)
        self.assertEqual(r["common_control"]["net_brl"],r["adx_gt22"]["net_brl"])
        self.assertEqual(r["common_control"]["trades"],r["adx_gt22"]["trades"])
        self.assertEqual(r["opportunities"].get("reject",0),0)
        with self.assertRaises(ValueError):
            run(p,s,contract="WINZ26",expected_price_sha="0"*64,expected_signal_sha=hashes[1])

if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--self-test",action="store_true")
    parser.add_argument("--prices")
    parser.add_argument("--signals")
    parser.add_argument("--contract")
    parser.add_argument("--price-sha")
    parser.add_argument("--signal-sha")
    args=parser.parse_args()
    if args.self_test:
        unittest.main(argv=["self-test"],verbosity=2)
    elif all((args.prices,args.signals,args.contract,args.price_sha,args.signal_sha)):
        print(json.dumps(run(Path(args.prices).read_bytes(),Path(args.signals).read_bytes(),
            contract=args.contract, expected_price_sha=args.price_sha,
            expected_signal_sha=args.signal_sha),indent=2))
    else:
        parser.error("provide both authorized TSVs, contract and verified hashes, or --self-test")
