"""Offline received-time counterfactual for QF008 V3 mini-only. No MT5 API."""
import argparse
from collections import Counter
from datetime import date, datetime, time, timezone
import gzip
import json
import math
from zoneinfo import ZoneInfo

from qf_mt5_calibration_shadow import _predict, load_pinned_model
from qf_mt5_data_profile import build_bins, candidates, feature_vectors

FIELDS = ("time", "time_msc", "bid", "ask", "last", "volume", "volume_real", "flags")


def audit(polls, *, model, pin, symbol, session, shift, allow_fixture=False):
    model = load_pinned_model(model, pin, allow_fixture=allow_fixture)
    if (model["schema"], model.get("arm"), model["asset"]) != (
        "qf008-rf-classifier-v1", "mini_original", symbol[:3]
    ):
        raise ValueError("expected original mini model for symbol")
    midnight = datetime.combine(date.fromisoformat(session), time(),
                                ZoneInfo("America/Sao_Paulo")).timestamp()
    previous_recv = -math.inf
    seen, frozen = Counter(), {}
    result = Counter()
    delays, probs = [], []
    latest_ms = None
    for poll in polls:
        if poll["symbol"] != symbol:
            continue
        if tuple(sorted(poll["fields"])) != tuple(sorted(FIELDS)):
            raise ValueError("unexpected archive fields")
        received = poll["received_utc"]
        if isinstance(received, str):
            dt = datetime.fromisoformat(received.replace("Z", "+00:00"))
            if dt.tzinfo is None:
                raise ValueError("timezone required")
            received = dt.astimezone(timezone.utc).timestamp()
        if not math.isfinite(received) or received < previous_recv:
            raise ValueError("nonmonotonic reception")
        previous_recv = received
        result["mini_polls"] += 1
        index = [poll["fields"].index(k) for k in FIELDS]
        batch = Counter()
        for values in poll["ticks"]:
            row = tuple(values[i] for i in index)
            ms = row[1]
            if not poll["raw_from"] * 1000 <= ms < poll["raw_to"] * 1000:
                raise ValueError("record outside query boundaries")
            # Same trade-only semantics. Never infer progress from quotes or
            # from a record stamped after its observed receive time.
            if not row[-1] & 24:
                continue
            if (ms // 1000 != row[0] or row[4] <= 0 or row[5] <= 0
                    or row[5] != row[6] or row[2] > row[3]):
                result["invalid_trade_rows"] += 1
                continue
            if ms / 1000 + shift > received:
                result["future_stamp_rows"] += 1
                continue
            batch[row] += 1
            latest_ms = ms if latest_ms is None else max(latest_ms, ms)
        for row, count in (batch - seen).items():
            sec = math.floor(row[1] / 1000 + shift - midnight)
            if sec - sec % 10 in frozen:
                result["late_arrivals_after_freeze"] += count
        seen |= batch  # max multiplicity, as polling queries overlap
        if latest_ms is None:
            continue
        rows = [dict(zip(FIELDS, row)) for row in seen.elements()]
        bins = build_bins(rows, symbol=symbol, role="mini", shift_seconds=shift,
                          hypothesis="archived_mini_received_time", session_date=session)["bins"]
        sides = candidates(bins)
        for k, evidence in bins.items():
            if k + 10 > latest_ms / 1000 + shift - midnight:
                continue
            if k in frozen:
                continue
            frozen[k] = tuple(evidence)
            result["closed_bins"] += 1
            if k not in sides:
                result["abstentions"] += 1
                continue
            vec = feature_vectors(bins, {}, k, sides[k])["mini_original"]
            p = _predict(model, vec)
            delay = received - (midnight + k + 11)
            delays.append(delay)
            probs.append(p)
            result["candidates"] += 1
            result["input_received_by_target"] += delay <= 0
            result["p_ge_053"] += p >= .53
            result["p_ge_053_and_input_received_by_target"] += p >= .53 and delay <= 0
    return {"mode": "offline_counterfactual_not_executable", "model_pin": pin,
            "orders_sent": 0, "counts": dict(result), "max_probability": max(probs, default=None),
            "min_input_delay_seconds": min(delays, default=None),
            "max_input_delay_seconds": max(delays, default=None)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", required=True)
    parser.add_argument("--manifest", required=True)
    parser.add_argument("--pin", required=True)
    parser.add_argument("--symbol", required=True)
    parser.add_argument("--session", required=True)
    parser.add_argument("--shift", required=True, type=int)
    a = parser.parse_args()
    with open(a.manifest, encoding="utf-8-sig") as fh:
        model = json.load(fh)
    with gzip.open(a.archive, mode="rt", encoding="utf-8-sig") as fh:
        out = audit(map(json.loads, fh), model=model, pin=a.pin, symbol=a.symbol,
                    session=a.session, shift=a.shift)
    print(json.dumps(out, sort_keys=True))


if __name__ == "__main__":
    main()
