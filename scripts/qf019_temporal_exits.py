"""QF019: fixed-horizon paper markout benchmark, no broker or orders.
CSV: timestamp (ISO 8601, explicit -03:00), asset (WIN/WDO), open,
base_signal, filtered_signal (-1/0/1). Signals must be known at bar close.
One contract. Entry next minute open, exit H minutes later at open.
This is an independent research proxy, not QF013 execution or a trained model.
"""
import argparse
import csv
import hashlib
import json
from collections import defaultdict
from datetime import datetime, timedelta
from decimal import Decimal as D
from pathlib import Path
from zoneinfo import ZoneInfo

SPEC = {"WIN": (D("5"), D("0.20"), D("1.00")),
        "WDO": (D("0.5"), D("10"), D("2.40"))}
HORIZONS = (1, 3, 5)
STRESS = (0, 1, 2)  # additional adverse ticks round-trip
MINUTE = timedelta(minutes=1)
TZ = ZoneInfo("America/Sao_Paulo")


def read_rows(path):
    rows = []
    with path.open(encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            t = datetime.fromisoformat(r["timestamp"])
            if (t.utcoffset() is None or t.second or t.microsecond
                    or t.utcoffset() != t.astimezone(TZ).utcoffset()):
                raise ValueError("explicit Sao Paulo minute timestamps required")
            t = t.astimezone(TZ)
            asset = r["asset"]
            tick, _, _ = SPEC[asset]
            price = D(r["open"])
            base, filtered = int(r["base_signal"]), int(r["filtered_signal"])
            if not price.is_finite() or price <= 0 or price % tick:
                raise ValueError("invalid open price")
            if base not in (-1, 0, 1) or filtered not in (0, base):
                raise ValueError("filter may reject, not reverse or create a signal")
            rows.append((t, asset, price, base, filtered))
    if not rows:
        raise ValueError("empty data")
    return rows


def summarize(values):
    equity = peak = dd = D(0)
    for v in values:
        equity += v
        peak = max(peak, equity)
        dd = max(dd, peak - equity)
    n = len(values)
    return {"trades": n, "net_brl": str(equity),
            "mean_brl": str(equity / n) if n else None,
            "positive": sum(v > 0 for v in values),
            "max_closed_trade_drawdown_brl": str(dd)}


def run(rows):
    groups = defaultdict(list)
    for row in rows:
        groups[row[1], row[0].date()].append(row)
    out = {}
    for asset in sorted({a for a, _ in groups}):
        tick, point, fee = SPEC[asset]
        sessions = sorted((d, r) for (a, d), r in groups.items() if a == asset)
        result = {}
        for h in HORIZONS:
            for name, column in (("base", 3), ("filtered", 4)):
                all_gross = []
                daily = []
                rejected = defaultdict(int)
                for day, session in sessions:
                    stamps = [r[0] for r in session]
                    if stamps != sorted(set(stamps)):
                        raise ValueError("duplicate or nonchronological asset/session timestamps")
                    idx = {r[0]: r for r in session}
                    gross = []
                    next_signal = None
                    for r in session:
                        t, side = r[0], r[column]
                        if side == 0 or not (915 <= t.hour*100+t.minute < 1355):
                            continue
                        if next_signal is not None and t < next_signal:
                            rejected["overlap"] += 1
                            continue
                        start, end = t+MINUTE, t+(h+1)*MINUTE
                        if end.date() != day or end.hour*100+end.minute > 1400:
                            rejected["session_end"] += 1
                            continue
                        if any(t+k*MINUTE not in idx for k in range(1, h+2)):
                            rejected["missing_minutes"] += 1
                            continue
                        gross.append(D(side)*(idx[end][2]-idx[start][2])*point)
                        next_signal = end
                    all_gross.extend(gross)
                    daily.append({"day": str(day), "trades": len(gross),
                                  "net_brl": {str(s): str(sum((v-fee-s*tick*point for v in gross), D(0))) for s in STRESS}})
                result[f"{name}_{h}m"] = {
                    "scenarios": {str(s): summarize([v-fee-s*tick*point for v in all_gross]) for s in STRESS},
                    "skipped": dict(rejected), "sessions": daily}
        out[asset] = result
    return {"research_only": True, "order_permission": False,
            "promotion_approved": False, "execution_pnl_available": False,
            "independent_holdout_verified": False,
            "baseline_flat_brl": "0", "results": out,
            "limitations": ["open-price markouts, not executable fills",
                            "no spread/book/latency model beyond fixed stress",
                            "signal causality and source coverage require independent verification",
                            "no horizon selection or model fitting",
                            "one active position per asset; no joint portfolio"]}


def self_test():
    import unittest

    class Tests(unittest.TestCase):
        def fixture(self, asset="WIN", side=1):
            t = datetime(2026, 12, 1, 9, 15, tzinfo=TZ)
            tick = SPEC[asset][0]
            return [(t+i*MINUTE, asset, D("100000")+side*i*tick,
                     side if i in (0, 1) else 0, side if i == 0 else 0)
                    for i in range(8)]

        def test_cost_and_next_open(self):
            r = run(self.fixture())["results"]["WIN"]["base_1m"]
            self.assertEqual(r["scenarios"]["0"]["net_brl"], "0.00")
            self.assertEqual(r["scenarios"]["2"]["net_brl"], "-2.00")
            self.assertEqual(r["skipped"]["overlap"], 1)

        def test_short_wdo(self):
            r = run(self.fixture("WDO", -1))["results"]["WDO"]["filtered_1m"]
            self.assertEqual(r["scenarios"]["0"]["net_brl"], "2.60")

        def test_missing_minute(self):
            rows = self.fixture()
            r = run([x for i,x in enumerate(rows) if i != 2])["results"]["WIN"]["filtered_1m"]
            self.assertEqual(r["scenarios"]["0"]["trades"], 0)
            self.assertEqual(r["skipped"]["missing_minutes"], 1)

        def test_duplicate(self):
            rows = self.fixture()
            with self.assertRaises(ValueError):
                run(rows + [rows[-1]])

        def test_no_same_bar(self):
            rows = self.fixture()
            rows[0] = (rows[0][0], "WIN", D("200000"), 1, 1)
            self.assertEqual(run(rows)["results"]["WIN"]["filtered_1m"]["scenarios"]["0"]["net_brl"], "0.00")

    return unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(Tests)).wasSuccessful()


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--self-test", action="store_true")
    p.add_argument("--manifest", type=Path)
    a = p.parse_args()
    if a.self_test:
        raise SystemExit(0 if self_test() else 1)
    if not a.manifest:
        p.error("--manifest required")
    m = json.loads(a.manifest.read_text(encoding="utf-8"))
    if (m.get("research_authorized") is not True
            or not isinstance(m.get("rights_reference"), str)
            or not m["rights_reference"].strip()
            or type(m.get("synthetic")) is not bool
            or m.get("timezone") != "America/Sao_Paulo"
            or m.get("signal_timing") != "closed_minute"):
        raise ValueError("source authorization, provenance and signal timing required")
    path = Path(m["path"])
    digest = lambda: hashlib.sha256(path.read_bytes()).hexdigest()
    if digest() != m["sha256"]:
        raise ValueError("source hash mismatch")
    rows = read_rows(path)
    if digest() != m["sha256"]:
        raise ValueError("source changed during read")
    print(json.dumps({**run(rows), "synthetic": m["synthetic"],
                      "source_sha256": m["sha256"]}, indent=2))
