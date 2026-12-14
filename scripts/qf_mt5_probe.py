"""QuantumFlow MT5 diagnostic: read-only; rejects all non-demo accounts."""
import argparse
import importlib
import json
import math
import re
import time
from collections import Counter
from datetime import datetime, timedelta, timezone

ROOTS = ("WIN", "WDO", "IND", "DOL")
DEFAULT_CODES = ("WINZ26", "WDOF27", "INDZ26", "DOLF27")
CONTRACT = re.compile(r"(WIN|WDO|IND|DOL)[FGHJKMNQUVXZ][0-9]{2}")


def require_demo(api):
    account = api.account_info()
    terminal = api.terminal_info()
    if account is None or terminal is None or not terminal.connected:
        raise RuntimeError("Terminal não conectado a uma conta")
    if account.trade_mode != api.ACCOUNT_TRADE_MODE_DEMO:
        raise RuntimeError("Conta não-demo bloqueada")
    return terminal


def trade_side(flags, buy, sell):
    b, s = bool(flags & buy), bool(flags & sell)
    return (1 if b else -1) if b != s else 0


def dist(values):
    if not values:
        return None
    v = sorted(values)
    return {f"p{p}": round(v[max(0, math.ceil(len(v) * p / 100) - 1)], 3)
            for p in (50, 95, 99)}


def stats(rows, api):
    if rows is None:
        return None
    times = [int(t["time_msc"]) for t in rows]
    sides = Counter(trade_side(int(t["flags"]), api.TICK_FLAG_BUY,
                               api.TICK_FLAG_SELL) for t in rows)
    seconds = (max(times) - min(times)) / 1000 if times else 0
    return dict(count=len(times), span_s=seconds, updates_per_s=round(len(times) / seconds, 4)
                if seconds > 0 else None, first_utc_ms=min(times, default=None),
                last_utc_ms=max(times, default=None), same_millisecond=len(times)-len(set(times)),
                backwards=sum(b < a for a, b in zip(times, times[1:])),
                last_positive=sum(float(t["last"]) > 0 for t in rows),
                volume_real_positive=sum(float(t["volume_real"]) > 0 for t in rows),
                volume_real_integral_positive=sum(
                    math.isfinite(v) and v > 0 and v.is_integer()
                    for v in (float(t["volume_real"]) for t in rows)),
                buy=sides[1], sell=sides[-1], unknown_or_conflict=sides[0])


def poll(api, symbols, seconds):
    if not symbols:
        return {}
    measurements = {s: {"ipc": [], "age": [], "seen": set(), "book_reads": 0,
                        "book_nonempty": 0, "levels_min": None, "levels_max": None}
                    for s in symbols}
    subscribed = set()
    elapsed_at = time.monotonic()
    try:
        for s in symbols:
            if api.market_book_add(s):
                subscribed.add(s)
        stop = time.monotonic() + seconds
        while time.monotonic() < stop:
            require_demo(api)
            for s, m in measurements.items():
                started = time.perf_counter_ns()
                tick = api.symbol_info_tick(s)
                m["ipc"].append((time.perf_counter_ns() - started) / 1e6)
                if tick is not None and tick.time_msc > 0 and tuple(tick) not in m["seen"]:
                    m["seen"].add(tuple(tick))
                    m["age"].append(time.time_ns() / 1e6 - tick.time_msc)
                if s in subscribed:
                    book = api.market_book_get(s)
                    m["book_reads"] += 1
                    if book:
                        m["book_nonempty"] += 1
                        levels = len({(r.type, r.price) for r in book})
                        vals = [v for v in (m["levels_min"], m["levels_max"], levels) if v is not None]
                        m["levels_min"], m["levels_max"] = min(vals), max(vals)
            time.sleep(0.2)
    finally:
        for s in subscribed:
            api.market_book_release(s)
    elapsed = time.monotonic() - elapsed_at
    return {s: dict(unique_last_tick_snapshots=len(m["seen"]), elapsed_s=round(elapsed, 3),
                    ipc_ms=dist(m["ipc"]), tick_age_ms=dist(m["age"]),
                    book_subscription=s in subscribed, book_reads=m["book_reads"],
                    book_nonempty=m["book_nonempty"], levels_min=m["levels_min"],
                    levels_max=m["levels_max"]) for s, m in measurements.items()}


def contract_codes(codes):
    if len(codes) != 4 or any(not CONTRACT.fullmatch(s) for s in codes):
        raise ValueError("Informe os quatro códigos de vencimento B3, sem aliases")
    by_root = {s[:3]: s for s in codes}
    if (set(by_root) != set(ROOTS) or by_root["WIN"][3:] != by_root["IND"][3:] or
            by_root["WDO"][3:] != by_root["DOL"][3:]):
        raise ValueError("O cheio e o mini precisam ter o mesmo vencimento")
    return tuple(by_root[r] for r in ROOTS)


def sample(api, start, end, seconds=10, check=False, codes=DEFAULT_CODES):
    codes = contract_codes(codes)
    terminal = require_demo(api)
    symbols = api.symbols_get()
    if symbols is None:
        raise RuntimeError("Não foi possível ler catálogo de símbolos")
    names = {x.name for x in symbols}
    found = {root: sorted(n for n in names if n.startswith(root)) for root in ROOTS}
    explicit_contracts = sorted(n for n in names if CONTRACT.fullmatch(n))
    selected = []
    result = dict(package=api.__version__, terminal_build=terminal.build,
                  account_mode="demo", terminal_trade_allowed=bool(terminal.trade_allowed),
                  external_trade_disabled=getattr(terminal, "tradeapi_disabled", None),
                  catalog_total=len(names), prefix_counts={r: len(v) for r, v in found.items()},
                  prefix_examples={r: v[:12] for r, v in found.items()},
                  utc_start=start.isoformat(), utc_end=end.isoformat(),
                  native_contract_identity_verified=False, symbols={}, orders_sent=0)
    # Small explicit research sample: Dec/26 índice, Jan/27 dólar.
    # Prefixes/continuous series are inventory only, never a B3 identification.
    result["canonical_exact_matches"] = explicit_contracts[:40]
    for s in codes:
        require_demo(api)
        if s not in names:
            result["symbols"][s] = {"status": "exact_symbol_not_listed"}
            continue
        if not api.symbol_select(s, True):
            result["symbols"][s] = {"status": "selection_failed", "api_error": api.last_error()[0]}
            continue
        selected.append(s)
        fields = api.symbol_info(s)
        per = {"status": "selected", "trade_mode": fields.trade_mode,
               "trade_execution_type": fields.trade_exemode, "book_depth_advertised": fields.ticks_bookdepth,
               "volume_min_lots": fields.volume_min, "tick_size": fields.trade_tick_size}
        for key, mode in [("all", api.COPY_TICKS_ALL), ("trade", api.COPY_TICKS_TRADE)]:
            rows = api.copy_ticks_range(s, start, end, mode)
            per[key] = stats(rows, api) if rows is not None else {"api_error": api.last_error()[0]}
        if check:
            require_demo(api)
            tick = api.symbol_info_tick(s)
            if tick is not None and tick.ask > 0 and fields.volume_min > 0:
                # Validation only. No API method for submission belongs in this script.
                reply = api.order_check(dict(action=api.TRADE_ACTION_DEAL, symbol=s,
                    volume=fields.volume_min, price=tick.ask, type=api.ORDER_TYPE_BUY))
                per["order_check"] = {"retcode": reply.retcode} if reply is not None else {
                    "api_error": api.last_error()[0]}
        result["symbols"][s] = per
    for s, data in poll(api, selected, seconds).items():
        result["symbols"][s]["poll"] = data
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--terminal", required=True)
    p.add_argument("--utc-start", required=True)
    p.add_argument("--minutes", type=int, default=5, choices=range(1, 61))
    p.add_argument("--poll-seconds", type=int, default=10, choices=range(1, 121))
    p.add_argument("--symbols", nargs=4, default=DEFAULT_CODES)
    p.add_argument("--check-only", action="store_true")
    a = p.parse_args()
    start = datetime.fromisoformat(a.utc_start.replace("Z", "+00:00"))
    if start.tzinfo is None or start.utcoffset() != timedelta(0):
        p.error("--utc-start requer UTC com offset explícito")
    api = importlib.import_module("MetaTrader5")
    if not api.initialize(a.terminal, timeout=15000, portable=True):
        p.exit(2, f"MT5 initialize falhou: código {api.last_error()[0]}\n")
    try:
        print(json.dumps(sample(api, start.astimezone(timezone.utc),
                                start + timedelta(minutes=a.minutes), a.poll_seconds,
                                a.check_only, a.symbols), indent=2, allow_nan=False))
    finally:
        api.shutdown()


if __name__ == "__main__":
    main()
