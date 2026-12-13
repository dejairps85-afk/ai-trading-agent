#!/usr/bin/env python3
"""Auditoria estrutural independente do painel de preços QF019 (Céu).

Pedido em 7678753366 / 7678929666 (ChatGPT): CLI reproduzível que audita o
TSV de preços M1 sem presumir fuso e sem esperar o TSV de sinais.

Uso (formato observado no painel exportado do Profit):
  python3 qf019_price_audit.py PRECO.tsv \
      --date-format "%m/%d/%Y %H:%M" --decimal "." \
      --window-start 09:15 --window-end 14:00

Saída: JSON somente com agregados (hash, contagens, datas, lacunas por
data/hora). Nenhum valor de preço é impresso. Lacunas não são preenchidas;
datas incompletas na janela são listadas separadamente.

Exit code: 0 sem erros estruturais; 2 com erros estruturais (o JSON com os
agregados continua sendo impresso). Cabeçalho divergente ou arquivo vazio
também retorna 2, com o erro no campo "fatal".
"""
import argparse
import hashlib
import json
import sys
from collections import Counter
from datetime import datetime, timedelta

EXPECTED_HEADER = ["Date", "Open", "High", "Low", "Close"]


def parse_price(raw, decimal):
    text = raw.strip()
    if decimal != ".":
        text = text.replace(decimal, ".")
    value = float(text)
    return value


def audit_bytes(data, date_format="%m/%d/%Y %H:%M", decimal=".",
                window_start="09:15", window_end="14:00"):
    result = {
        "sha256": hashlib.sha256(data).hexdigest(),
        "bytes": len(data),
        "date_format": date_format,
        "decimal_separator": decimal,
        "window": {"start": window_start, "end_exclusive": window_end},
        "fatal": None,
        "header_ok": False,
        "data_rows": 0,
        "bad_timestamp_rows": 0,
        "bad_price_rows": 0,
        "non_positive_price_rows": 0,
        "ohlc_invariant_violations": 0,
        "duplicate_timestamps": 0,
        "order": "empty",
        "order_inversions": 0,
        "unique_minutes": 0,
        "dates": 0,
        "first_minute": None,
        "last_minute": None,
        "intraday_gaps": 0,
        "intraday_gap_examples": [],
        "complete_dates_in_window": 0,
        "incomplete_dates_in_window": [],
        "missing_minutes_in_window": {},
    }
    text = data.decode("utf-8", errors="replace")
    lines = [ln for ln in text.splitlines() if ln.strip()]
    if not lines:
        result["fatal"] = "arquivo vazio"
        return result
    header = lines[0].split("\t")
    if header != EXPECTED_HEADER:
        result["fatal"] = f"cabeçalho divergente: esperado {EXPECTED_HEADER}, recebido {header}"
        return result
    result["header_ok"] = True

    ws_h, ws_m = (int(x) for x in window_start.split(":"))
    we_h, we_m = (int(x) for x in window_end.split(":"))
    window_minutes = (we_h * 60 + we_m) - (ws_h * 60 + ws_m)

    timestamps = []
    seen = Counter()
    per_date_minutes = {}
    for line in lines[1:]:
        parts = line.split("\t")
        result["data_rows"] += 1
        if len(parts) != 5:
            result["bad_price_rows"] += 1
            continue
        try:
            ts = datetime.strptime(parts[0].strip(), date_format)
        except ValueError:
            result["bad_timestamp_rows"] += 1
            continue
        timestamps.append(ts)
        seen[ts] += 1
        per_date_minutes.setdefault(ts.date(), set()).add(ts.hour * 60 + ts.minute)
        try:
            o, h, l, c = (parse_price(p, decimal) for p in parts[1:5])
        except ValueError:
            result["bad_price_rows"] += 1
            continue
        if min(o, h, l, c) <= 0:
            result["non_positive_price_rows"] += 1
            continue
        if h < max(o, c) or l > min(o, c) or h < l:
            result["ohlc_invariant_violations"] += 1

    result["duplicate_timestamps"] = sum(1 for ts, n in seen.items() if n > 1)
    result["unique_minutes"] = len(seen)
    result["dates"] = len(per_date_minutes)
    if timestamps:
        result["first_minute"] = min(timestamps).isoformat(timespec="minutes")
        result["last_minute"] = max(timestamps).isoformat(timespec="minutes")

    if len(timestamps) >= 2:
        diffs = [(timestamps[i + 1] - timestamps[i]).total_seconds()
                 for i in range(len(timestamps) - 1)]
        asc = sum(1 for d in diffs if d > 0)
        desc = sum(1 for d in diffs if d < 0)
        if asc and desc:
            result["order"] = "mixed"
            result["order_inversions"] = min(asc, desc)
        elif desc:
            result["order"] = "descending"
            result["order_inversions"] = asc
        elif asc:
            result["order"] = "ascending"
            result["order_inversions"] = desc
        else:
            result["order"] = "constant"

    ordered = sorted(set(timestamps))
    gaps = []
    for a, b in zip(ordered, ordered[1:]):
        if a.date() == b.date() and (b - a) > timedelta(minutes=1):
            gaps.append((a, b))
    result["intraday_gaps"] = len(gaps)
    result["intraday_gap_examples"] = [
        {"date": a.date().isoformat(),
         "after": a.strftime("%H:%M"), "before": b.strftime("%H:%M"),
         "missing_minutes": int((b - a).total_seconds() // 60) - 1}
        for a, b in gaps[:10]
    ]

    expected = set(range(ws_h * 60 + ws_m, we_h * 60 + we_m))
    incomplete = []
    missing_map = {}
    for day in sorted(per_date_minutes):
        present_in_window = per_date_minutes[day] & expected
        if not present_in_window:
            continue
        missing = expected - present_in_window
        if missing:
            incomplete.append(day.isoformat())
            missing_map[day.isoformat()] = len(missing)
    result["incomplete_dates_in_window"] = incomplete
    result["missing_minutes_in_window"] = missing_map
    result["complete_dates_in_window"] = (
        sum(1 for day in per_date_minutes
            if (per_date_minutes[day] & expected) == expected)
    )
    result["window_minutes_expected"] = window_minutes
    return result


def has_structural_errors(result):
    if result["fatal"]:
        return True
    return any(result[k] for k in (
        "bad_timestamp_rows", "bad_price_rows", "non_positive_price_rows",
        "ohlc_invariant_violations", "duplicate_timestamps",
        "order_inversions",
    ))


def main(argv=None):
    ap = argparse.ArgumentParser(description="Auditoria estrutural TSV de preços QF019")
    ap.add_argument("path", help="arquivo TSV do painel de preços")
    ap.add_argument("--date-format", default="%m/%d/%Y %H:%M")
    ap.add_argument("--decimal", default=".")
    ap.add_argument("--window-start", default="09:15")
    ap.add_argument("--window-end", default="14:00")
    args = ap.parse_args(argv)
    with open(args.path, "rb") as fh:
        data = fh.read()
    result = audit_bytes(data, args.date_format, args.decimal,
                         args.window_start, args.window_end)
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 2 if has_structural_errors(result) else 0


if __name__ == "__main__":
    raise SystemExit(main())
