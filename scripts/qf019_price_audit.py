#!/usr/bin/env python3
"""Auditoria estrutural independente do painel de preços QF019 (Céu) — v2.

Correções ao pedido ALTO em 7679199872 (ChatGPT):
- Decimal finito positivo (regex explícita; NaN/inf rejeitados, sem float).
- Grade de tick por ativo: WIN=5, WDO=0.5 (--asset, padrão WIN).
- Segundo/microssegundo != 0 (ou tz embutido) conta como timestamp inválido.
- Cobertura temporal separada da cobertura válida (só linhas com preço
  finito, positivo, na grade e OHLC válido contam como válidas).
- Datas presentes no arquivo mas com zero minutos na janela são contadas
  separadamente, não ignoradas.
- Janela vazia (end <= start) é fatal. Arquivo só com cabeçalho é fatal.
- Convenção registrada: janela [start, end) exclusiva no fim
  (09:15-14:00 = 285 minutos). NOTA: qf019_verified_import.py usa 286
  aberturas incluindo a barra de saída 14:00 — reconciliar antes da
  rodada real; os dois números são reportados, nenhum é presumido.

Saída: JSON somente com agregados. Nenhum valor de preço é impresso.
Exit: 0 sem erros estruturais; 2 com erros (JSON continua impresso).
"""
import argparse
import hashlib
import json
import re
from collections import Counter
from datetime import datetime, timedelta
from decimal import Decimal

EXPECTED_HEADER = ["Date", "Open", "High", "Low", "Close"]
TICKS = {"WIN": Decimal("5"), "WDO": Decimal("0.5")}


def parse_price(raw, decimal):
    text = raw.strip()
    sep = re.escape(decimal)
    other = "," if decimal == "." else "."
    if other in text:
        raise ValueError("separador decimal ambiguo")
    if not re.fullmatch(r"[+-]?\d+(?:" + sep + r"\d+)?", text):
        raise ValueError("celula numerica invalida")
    value = Decimal(text.replace(decimal, "."))
    if not value.is_finite():
        raise ValueError("valor nao finito")
    return value


def audit_bytes(data, date_format="%m/%d/%Y %H:%M", decimal=".",
                window_start="09:15", window_end="14:00", asset="WIN"):
    tick = TICKS[asset]
    result = {
        "sha256": hashlib.sha256(data).hexdigest(),
        "bytes": len(data),
        "date_format": date_format,
        "decimal_separator": decimal,
        "asset": asset,
        "tick": str(tick),
        "window": {"start": window_start, "end_exclusive": window_end,
                   "convention": "[start,end) fim exclusivo"},
        "fatal": None,
        "header_ok": False,
        "data_rows": 0,
        "bad_timestamp_rows": 0,
        "bad_price_rows": 0,
        "non_finite_or_invalid_price_rows": 0,
        "non_positive_price_rows": 0,
        "off_tick_rows": 0,
        "ohlc_invariant_violations": 0,
        "duplicate_timestamps": 0,
        "order": "empty",
        "order_inversions": 0,
        "unique_minutes_temporal": 0,
        "unique_minutes_valid": 0,
        "dates_present": 0,
        "dates_with_zero_window_minutes_temporal": 0,
        "first_minute": None,
        "last_minute": None,
        "intraday_gaps": 0,
        "intraday_gap_examples": [],
        "complete_dates_in_window_temporal": 0,
        "complete_dates_in_window_valid": 0,
        "incomplete_dates_in_window_temporal": [],
        "incomplete_dates_in_window_valid": [],
        "missing_minutes_in_window_temporal": {},
        "missing_minutes_in_window_valid": {},
    }
    try:
        ws_h, ws_m = (int(x) for x in window_start.split(":"))
        we_h, we_m = (int(x) for x in window_end.split(":"))
    except Exception:
        result["fatal"] = "janela invalida"
        return result
    window_minutes = (we_h * 60 + we_m) - (ws_h * 60 + ws_m)
    result["window_minutes_expected"] = window_minutes
    if window_minutes <= 0:
        result["fatal"] = "janela vazia (end <= start)"
        return result

    text = data.decode("utf-8", errors="replace")
    lines = [ln for ln in text.splitlines() if ln.strip()]
    if not lines:
        result["fatal"] = "arquivo vazio"
        return result
    header = lines[0].split("\t")
    if header != EXPECTED_HEADER:
        result["fatal"] = f"cabecalho divergente: esperado {EXPECTED_HEADER}, recebido {header}"
        return result
    result["header_ok"] = True
    if len(lines) < 2:
        result["fatal"] = "arquivo so com cabecalho, sem linhas de dados"
        return result

    timestamps = []
    seen = Counter()
    seen_valid = Counter()
    per_date_temporal = {}
    per_date_valid = {}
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
        if ts.tzinfo is not None or ts.second != 0 or ts.microsecond != 0:
            result["bad_timestamp_rows"] += 1
            continue
        timestamps.append(ts)
        seen[ts] += 1
        minute = ts.hour * 60 + ts.minute
        per_date_temporal.setdefault(ts.date(), set()).add(minute)
        try:
            o, h, l, c = (parse_price(p, decimal) for p in parts[1:5])
        except ValueError:
            result["non_finite_or_invalid_price_rows"] += 1
            continue
        if min(o, h, l, c) <= 0:
            result["non_positive_price_rows"] += 1
            continue
        if any(x % tick != 0 for x in (o, h, l, c)):
            result["off_tick_rows"] += 1
            continue
        if h < max(o, c) or l > min(o, c) or h < l:
            result["ohlc_invariant_violations"] += 1
            continue
        seen_valid[ts] += 1
        per_date_valid.setdefault(ts.date(), set()).add(minute)

    result["duplicate_timestamps"] = sum(1 for ts, n in seen.items() if n > 1)
    result["unique_minutes_temporal"] = len(seen)
    result["unique_minutes_valid"] = len(seen_valid)
    result["dates_present"] = len(per_date_temporal)
    if timestamps:
        result["first_minute"] = min(timestamps).isoformat(timespec="minutes")
        result["last_minute"] = max(timestamps).isoformat(timespec="minutes")

    if len(timestamps) >= 2:
        diffs = [(timestamps[i + 1] - timestamps[i]).total_seconds()
                 for i in range(len(timestamps) - 1)]
        asc = sum(1 for d in diffs if d > 0)
        desc = sum(1 for d in diffs if d < 0)
        if asc and desc:
            result["order"] = "mixed"; result["order_inversions"] = min(asc, desc)
        elif desc:
            result["order"] = "descending"; result["order_inversions"] = asc
        elif asc:
            result["order"] = "ascending"; result["order_inversions"] = desc
        else:
            result["order"] = "constant"

    ordered = sorted(set(timestamps))
    gaps = []
    for a, b in zip(ordered, ordered[1:]):
        if a.date() == b.date() and (b - a) > timedelta(minutes=1):
            gaps.append((a, b))
    result["intraday_gaps"] = len(gaps)
    result["intraday_gap_examples"] = [
        {"date": a.date().isoformat(), "after": a.strftime("%H:%M"),
         "before": b.strftime("%H:%M"),
         "missing_minutes": int((b - a).total_seconds() // 60) - 1}
        for a, b in gaps[:10]]

    expected = set(range(ws_h * 60 + ws_m, we_h * 60 + we_m))

    def coverage(per_date, label):
        incomplete, missing_map, complete, zero = [], {}, 0, 0
        for day in sorted(set(per_date_temporal) | set(per_date)):
            if day in per_date_temporal and not (per_date_temporal[day] & expected):
                zero += 1
            present = per_date.get(day, set()) & expected
            miss = expected - present
            if miss:
                incomplete.append(day.isoformat())
                missing_map[day.isoformat()] = len(miss)
            elif present == expected:
                complete += 1
        result[f"complete_dates_in_window_{label}"] = complete
        result[f"incomplete_dates_in_window_{label}"] = incomplete
        result[f"missing_minutes_in_window_{label}"] = missing_map
        return zero

    zero_temporal = coverage(per_date_temporal, "temporal")
    coverage(per_date_valid, "valid")
    result["dates_with_zero_window_minutes_temporal"] = zero_temporal
    return result


def has_structural_errors(result):
    if result["fatal"]:
        return True
    return any(result[k] for k in (
        "bad_timestamp_rows", "bad_price_rows", "non_finite_or_invalid_price_rows",
        "non_positive_price_rows", "off_tick_rows",
        "ohlc_invariant_violations", "duplicate_timestamps", "order_inversions"))


def main(argv=None):
    ap = argparse.ArgumentParser(description="Auditoria estrutural TSV de precos QF019 v2")
    ap.add_argument("path")
    ap.add_argument("--date-format", default="%m/%d/%Y %H:%M")
    ap.add_argument("--decimal", default=".")
    ap.add_argument("--window-start", default="09:15")
    ap.add_argument("--window-end", default="14:00")
    ap.add_argument("--asset", default="WIN", choices=sorted(TICKS))
    args = ap.parse_args(argv)
    with open(args.path, "rb") as fh:
        data = fh.read()
    result = audit_bytes(data, args.date_format, args.decimal,
                         args.window_start, args.window_end, args.asset)
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 2 if has_structural_errors(result) else 0


if __name__ == "__main__":
    raise SystemExit(main())
