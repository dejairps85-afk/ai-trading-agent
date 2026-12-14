"""Compare normalized simulated round trips with frozen reference markouts.

Offline only. Inputs are normalized CSVs (not raw Profit exports), in the same
exchange-local time zone, with columns side,quantity,entry_at,exit_at,
entry_price,exit_price; optional signal_at and exit_reason. Timestamps use
YYYY-MM-DDTHH:MM:SS[.ffffff]. A Replay price must come from a Filled event.
One fixed session, WIN, one contract. Output contains aggregates only.
"""
import argparse
import csv
from datetime import date, datetime, time
from decimal import Decimal
import hashlib
import io
import json
from pathlib import Path


FIELDS = {"side", "quantity", "entry_at", "exit_at", "entry_price", "exit_price"}
TICK = Decimal(5)
BRL_PER_POINT = Decimal("0.20")


def timestamp(value, session):
    ts = datetime.fromisoformat(value)
    if ts.tzinfo is not None or ts.date() != session or "T" not in value:
        raise ValueError("use timestamps in the selected exchange-local session")
    return ts


def price(value):
    v = Decimal(value)
    if not v.is_finite() or v <= 0 or v % TICK:
        raise ValueError("invalid WIN price or tick grid")
    return v


def parse(data, session):
    reader = csv.DictReader(io.StringIO(data.decode("utf-8-sig")))
    header = reader.fieldnames or []
    if not FIELDS <= set(header) or len(header) != len(set(header)):
        raise ValueError("missing or duplicate CSV columns")
    items = {}
    for row in reader:
        if None in row or any(row[k] is None for k in FIELDS):
            raise ValueError("malformed CSV row")
        side = row["side"].strip().upper()
        if side not in {"BUY", "SELL"} or row["quantity"].strip() != "1":
            raise ValueError("expected BUY/SELL and exactly 1 contract")
        entry, exit_ = (timestamp(row[k], session) for k in ("entry_at", "exit_at"))
        sig = timestamp(row["signal_at"], session) if row.get("signal_at") else None
        if (not time(9, 15) <= entry.time() < time(14) or exit_ < entry
                or (sig is not None and sig > entry)):
            raise ValueError("invalid entry window or timestamp order")
        k = (entry.replace(second=0, microsecond=0), side)
        if k in items:
            raise ValueError("ambiguous match: same entry minute and side")
        a, b = (price(row[k]) for k in ("entry_price", "exit_price"))
        points = (b - a) * (1 if side == "BUY" else -1)
        items[k] = (entry, exit_, a, b, points, sig, row.get("exit_reason") or None)
    ordered = sorted(items.values())
    if any(first[1] > second[0] for first, second in zip(ordered, ordered[1:])):
        raise ValueError("overlapping round trips")
    return items


def compare(reference, replay, session):
    ref, run = parse(reference, session), parse(replay, session)
    shared = ref.keys() & run.keys()
    only_ref, only_run = ref.keys() - shared, run.keys() - shared
    entry_adverse = exit_adverse = Decimal(0)
    entry_minute_matches = exit_minute_matches = exit_price_matches = 0
    signals_compared = signal_matches = reasons_compared = reason_matches = 0
    for key in shared:
        a, b = ref[key], run[key]
        sign = 1 if key[1] == "BUY" else -1
        entry_adverse += sign * (b[2] - a[2])
        exit_adverse += sign * (a[3] - b[3])
        entry_minute_matches += 1
        exit_minute_matches += a[1].replace(second=0, microsecond=0) == b[1].replace(second=0, microsecond=0)
        exit_price_matches += a[3] == b[3]
        if a[5] is not None and b[5] is not None:
            signals_compared += 1
            signal_matches += a[5] == b[5]
        if a[6] and b[6]:
            reasons_compared += 1
            reason_matches += a[6] == b[6]

    def stats(items, keys):
        points = sum((items[k][4] for k in keys), Decimal(0))
        return {"trades": len(keys), "points": str(points),
                "gross_brl_from_prices": str(points * BRL_PER_POINT)}

    r_all, b_all = stats(ref, ref.keys()), stats(run, run.keys())
    observed_delta = Decimal(b_all["points"]) - Decimal(r_all["points"])
    count_delta = (Decimal(stats(run, only_run)["points"])
                   - Decimal(stats(ref, only_ref)["points"]))
    if observed_delta != count_delta - entry_adverse - exit_adverse:
        raise ArithmeticError("accounting discrepancy")
    return {
        "replay_minus_reference_points": str(observed_delta),
        "unpaired_contribution_points": str(count_delta),
        "reference_exits_after_1400_minute": sum(t[1].time() >= time(14, 1) for t in ref.values()),
        "replay_exits_after_1400_minute": sum(t[1].time() >= time(14, 1) for t in run.values()),
        "session": session.isoformat(), "mode": "offline_simulated_comparison",
        "match": "exact entry minute plus side; no nearest-time matching",
        "input_sha256": {"reference": hashlib.sha256(reference).hexdigest(),
                         "replay": hashlib.sha256(replay).hexdigest()},
        "reference": r_all, "replay": b_all, "matched_trades": len(shared),
        "reference_only": stats(ref, only_ref), "replay_only": stats(run, only_run),
        "reference_matched": stats(ref, shared), "replay_matched": stats(run, shared),
        "matched_entry_price_delta_adverse_points": str(entry_adverse),
        "matched_exit_price_delta_adverse_points": str(exit_adverse),
        "matched_entry_minute": entry_minute_matches,
        "matched_entry_price": sum(ref[k][2] == run[k][2] for k in shared),
        "matched_exit_minute": exit_minute_matches, "matched_exit_price": exit_price_matches,
        "signal_timestamp_pairs_compared": signals_compared,
        "signal_timestamp_pairs_equal": signal_matches, "exit_reason_pairs_compared": reasons_compared,
        "exit_reason_pairs_equal": reason_matches,
        "costs": "not deducted; no brokerage, fees, or additional slippage assumed",
        "coverage": "normalized closed trips only; rejected orders and source completeness not verified",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reference", type=Path)
    parser.add_argument("replay", type=Path)
    parser.add_argument("--session", required=True, type=date.fromisoformat)
    args = parser.parse_args()
    try:
        report = compare(args.reference.read_bytes(), args.replay.read_bytes(), args.session)
    except (ValueError, ArithmeticError, OSError) as exc:
        parser.exit(2, f"comparison failed: {exc}\n")
    print(json.dumps(report, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
