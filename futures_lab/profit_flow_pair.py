"""Synthetic-only analysis of synchronized Profit Trade flow; no orders."""
import json
import re
from datetime import date, datetime, timedelta
from pathlib import Path

from .profit_trade_parquet import SIDES, WIDTHS, sha256

EXPERIMENTAL_LOTS = {"full": (50, 100), "mini": (250,)}


def _symbol_pair(full, mini):
    if not (re.fullmatch(r"(IND|DOL)[FGHJKMNQUVXZ][0-9]{2}", full)
            and mini == {"IND": "WIN", "DOL": "WDO"}[full[:3]] + full[3:]):
        raise ValueError("explicit same-expiry IND/WIN or DOL/WDO pair required")


def _aggregate(rows, symbol, day, seconds, lots):
    bins = {}
    midnight = datetime.combine(day, datetime.min.time())
    for row in rows:
        t, qty, side = row["timestamp_local"], row["quantity"], row["label"]
        if (row["symbol"] != symbol or row["session_date"] != day
                or not isinstance(t, datetime) or t.tzinfo is not None
                or t.date() != day or t.microsecond or type(qty) is not int
                or qty <= 0 or side not in SIDES):
            raise ValueError("invalid event in contract/session")
        second = (t - midnight).seconds
        k = second - second % seconds
        if k not in bins:
            bins[k] = {"volume": dict.fromkeys(SIDES, 0),
                       "count": dict.fromkeys(SIDES, 0),
                       "large_count": {str(q): dict.fromkeys(SIDES, 0) for q in lots},
                       "large_volume": {str(q): dict.fromkeys(SIDES, 0) for q in lots}}
        b = bins[k]
        b["volume"][side] += qty
        b["count"][side] += 1
        for q in lots:
            if qty >= q:
                b["large_count"][str(q)][side] += 1
                b["large_volume"][str(q)][side] += qty
    previous_k, streak = None, 0
    for k, b in sorted(bins.items()):
        buy, sell = (b["volume"][s] for s in ("Buyer", "Seller"))
        delta = buy - sell
        sign = (delta > 0) - (delta < 0)
        if previous_k is None or k - previous_k != seconds or streak * sign <= 0:
            streak = 0
        streak += sign
        previous_k = k
        b.update(delta=delta, imbalance=(delta / (buy + sell) if buy + sell else None),
                 persistence=streak if buy + sell else None)
    return bins


def _align(full_rows, mini_rows, *, full, mini, day, seconds):
    _symbol_pair(full, mini)
    if type(day) is not date or type(seconds) is not int or seconds not in WIDTHS:
        raise ValueError("explicit session and valid bucket width required")
    f = _aggregate(full_rows, full, day, seconds, EXPERIMENTAL_LOTS["full"])
    m = _aggregate(mini_rows, mini, day, seconds, EXPERIMENTAL_LOTS["mini"])
    midnight = datetime.combine(day, datetime.min.time())
    aligned = []
    for k in sorted(f.keys() | m.keys()):
        a, b = f.get(k), m.get(k)
        x, y = (a["imbalance"] if a else None), (b["imbalance"] if b else None)
        comparable = x is not None and y is not None
        aligned.append({"start_local": midnight + timedelta(seconds=k),
                        "available_from_local": midnight + timedelta(seconds=k + seconds),
                        "full": a, "mini": b,
                        "imbalance_difference": x - y if comparable else None,
                        "direction_conflict": x * y < 0 if comparable else None})
    return aligned


def _manifest(root):
    record = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    if (record.get("synthetic") is not True or record.get("verified_timezone") is not None
            or record.get("rights_reference") is not None
            or any(record.get(k) is not False for k in (
                "training_approved", "live_approved", "order_permission"))):
        raise ValueError("only synthetic unapproved converter artifacts are allowed")
    return record


def _trades(root, record, *, include_price=False):
    import pyarrow.parquet as pq

    source = root / "trades.parquet"
    expected = record["artifact_sha256"]["trades.parquet"]
    if source.is_symlink() or sha256(source) != expected:
        raise ValueError("trade Parquet hash mismatch")
    names = ["symbol", "session_date", "timestamp_local", "quantity", "label"]
    if include_price:
        names.append("price")
    pf = pq.ParquetFile(source)
    if not pf.metadata.num_rows or pf.metadata.num_rows != record["rows"]:
        raise ValueError("trade Parquet row count mismatch")
    for batch in pf.iter_batches(columns=names):
        yield from batch.to_pylist()
    if sha256(source) != expected:
        raise ValueError("trade Parquet changed during analysis")


def analyze_synthetic_pair(full_dir, mini_dir, *, seconds):
    """Pair exact wall-clock bins with nulls for missing data; no real-data path."""
    fd, md = Path(full_dir), Path(mini_dir)
    f, m = _manifest(fd), _manifest(md)
    full, mini = f["symbol"], m["symbol"]
    day = date.fromisoformat(f["session_date"])
    if f["session_date"] != m["session_date"]:
        raise ValueError("cannot mix sessions")
    rows = _align(_trades(fd, f), _trades(md, m), full=full, mini=mini, day=day,
                  seconds=seconds)
    return dict(full_symbol=full, mini_symbol=mini, session_date=day, seconds=seconds,
                rows=rows, thresholds=EXPERIMENTAL_LOTS.copy(), synthetic=True,
                complete_session_verified=False, training_approved=False,
                live_approved=False, order_permission=False)
