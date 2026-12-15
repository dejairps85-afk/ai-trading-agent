"""QuantumFlow Clear DEMO preflight and live observation. No trading API used."""
import argparse
import collections
import datetime as dt
import hashlib
import json
import math
import pathlib
import time

UTC = dt.timezone.utc
BRT = dt.timezone(dt.timedelta(hours=-3))
TERMINAL = r"C:\QuantumFlow\mt5-clear-demo\terminal\terminal64.exe"
SERVER = "ClearInvestimentos-DEMO"
SYMBOLS = ("WINZ26", "INDZ26", "WDOF27", "DOLF27")
FIELDS = ("time", "time_msc", "bid", "ask", "last", "volume", "volume_real", "flags")


def guard(m):
    a, t = m.account_info(), m.terminal_info()
    if (not a or not t or not t.connected or a.server != SERVER
        or a.trade_mode != m.ACCOUNT_TRADE_MODE_DEMO
        or not pathlib.PureWindowsPath(t.path, "terminal64.exe") == pathlib.PureWindowsPath(TERMINAL)):
        raise RuntimeError("CLEAR_DEMO_OR_TERMINAL_NOT_VERIFIED")


def digest_rows(rows, flags, lo, hi):
    b, a, last, volume, buy, sell = flags
    counts = collections.Counter()
    hs = hashlib.sha256()
    prev = first = None
    for x in rows:
        sec, ms, bid, ask, price, vol, real, bits = [x[k] for k in FIELDS]
        ms, bits = int(ms), int(bits)
        if not lo <= ms < hi:
            counts["outside_half_open"] += 1
            continue
        counts["rows"] += 1
        hs.update((json.dumps([int(sec), ms, float(bid), float(ask), float(price),
                              int(vol), float(real), bits], separators=(",", ":")) + chr(10)).encode())
        if prev is not None and ms < prev:
            counts["reordered"] += 1
        if prev == ms:
            counts["same_ms_adjacent"] += 1
        first = ms if first is None else first
        prev = ms
        if int(sec) != ms // 1000:
            counts["time_fields_disagree"] += 1
        if not all(math.isfinite(float(v)) and v >= 0 for v in (bid, ask, price, vol, real)):
            counts["invalid_numeric"] += 1
            continue
        if bid > 0 and ask > 0 and bid > ask:
            counts["crossed"] += 1
        if bits & (b | a):
            counts["bid_ask_flag"] += 1
        if bits & (last | volume):
            counts["last_volume_flag"] += 1
            counts["nonpositive_trade_price_or_real_volume"] += int(price <= 0 or real <= 0)
            side = bits & (buy | sell)
            counts["buy_flag" if side == buy else "sell_flag" if side == sell else "unknown_or_conflicting"] += 1
        elif bits & (buy | sell):
            counts["side_without_last_volume"] += 1
    return {"counts": dict(counts), "first_ms": first, "last_ms": prev,
            "sha256_ordered_rows": hs.hexdigest(),
            "status": "EMPTY" if not counts["rows"] else "REVIEW" if any(counts[k] for k in
                      ("reordered", "crossed", "time_fields_disagree", "invalid_numeric")) else "STRUCTURAL_ONLY"}


def book_summary(entries, offers, bids):
    if not entries:
        return "empty", None
    if any(e.type not in offers | bids or not math.isfinite(e.price) or e.price <= 0 or
           not math.isfinite(float(getattr(e, "volume_dbl", e.volume))) or
           float(getattr(e, "volume_dbl", e.volume)) < 0 for e in entries):
        return "invalid_level", len(entries)
    ask = [e.price for e in entries if e.type in offers]
    bid = [e.price for e in entries if e.type in bids]
    return ("one_sided" if not ask or not bid else
            "crossed" if max(bid) > min(ask) else "two_sided"), len(entries)


def run(m, samples, interval):
    guard(m)
    start = dt.datetime.now(UTC)
    out = {"mode": "DEMO_READ_ONLY", "server": SERVER, "started_utc": start.isoformat(),
           "started_brasilia": start.astimezone(BRT).isoformat(), "sdk_version": m.__version__,
           "symbols": {}, "warnings": [
           "BUY/SELL flags are provider labels, not verified aggressor.",
           "Book snapshots are not order-level MBO history.",
           "Local API duration is not feed latency; raw timestamps are not relabeled.",
           "This probe does not approve the feed or authorize inference."]}
    subs = []
    try:
        for sym in SYMBOLS:
            row = out["symbols"][sym] = {}
            meta = m.symbol_info(sym)
            if meta is None:
                row["lookup_error"] = m.last_error()[0]
                continue
            row["metadata"] = {k: getattr(meta, k, None) for k in
                ("name", "description", "exchange", "custom", "expiration_time", "trade_tick_size",
                 "trade_contract_size", "trade_calc_mode", "chart_mode", "ticks_bookdepth")}
            row["book"] = {"counts": {}, "max_levels": 0, "first_snapshot_utc": None, "last_snapshot_utc": None}
            if m.market_book_add(sym):
                subs.append(sym)
            else:
                row["book"]["subscribe_error"] = m.last_error()[0]
        offers = {getattr(m, "BOOK_TYPE_SELL", 1)}
        bids = {getattr(m, "BOOK_TYPE_BUY", 2)}
        for name, side in (("BOOK_TYPE_SELL_MARKET", offers), ("BOOK_TYPE_BUY_MARKET", bids)):
            value = getattr(m, name, None)
            if value is not None:
                side.add(value)
        for n in range(samples):
            guard(m)
            deadline = time.monotonic() + interval
            for sym in subs:
                snap = m.market_book_get(sym)
                now = dt.datetime.now(UTC).isoformat()
                b = out["symbols"][sym]["book"]
                status, level = ("none", None) if snap is None else book_summary(snap, offers, bids)
                if snap is None:
                    b["last_provider_error"] = m.last_error()[0]
                b["counts"][status] = b["counts"].get(status, 0) + 1
                if level is not None:
                    b["first_snapshot_utc"] = b["first_snapshot_utc"] or now
                    b["last_snapshot_utc"] = now
                    b["max_levels"] = max(b["max_levels"], level)
            if n + 1 < samples:
                time.sleep(max(0, deadline-time.monotonic()))
        guard(m)
        end = dt.datetime.now(UTC)
        begin = end - dt.timedelta(minutes=2)
        out["history_half_open_utc"] = [begin.isoformat(), end.isoformat()]
        lo, hi = (int(t.timestamp()*1000) for t in (begin, end))
        flag_set = (m.TICK_FLAG_BID, m.TICK_FLAG_ASK, m.TICK_FLAG_LAST,
                    m.TICK_FLAG_VOLUME, m.TICK_FLAG_BUY, m.TICK_FLAG_SELL)
        for sym, row in out["symbols"].items():
            if "metadata" not in row:
                continue
            guard(m)
            tick = m.symbol_info_tick(sym)
            row["latest_tick"] = None if tick is None else {"time": tick.time, "time_msc": tick.time_msc,
                "raw_clock_delta_ms": int(dt.datetime.now(UTC).timestamp()*1000) - tick.time_msc}
            row["history"] = {}
            for mode, kind in (("ALL", m.COPY_TICKS_ALL), ("TRADE", m.COPY_TICKS_TRADE), ("INFO", m.COPY_TICKS_INFO)):
                t0 = time.perf_counter_ns()
                ticks = m.copy_ticks_range(sym, begin, end, kind)
                elapsed = round((time.perf_counter_ns()-t0)/1e6, 3)
                if ticks is None:
                    summary = {"status": "API_ERROR", "code": m.last_error()[0]}
                elif not set(FIELDS).issubset(ticks.dtype.names or ()):
                    summary = {"status": "SCHEMA_MISMATCH"}
                else:
                    summary = digest_rows(ticks, flag_set, lo, hi)
                row["history"][mode] = {"local_api_ms": elapsed, **summary}
        guard(m)
        out["status"] = "OBSERVATION_ONLY"
        return out
    finally:
        for sym in subs:
            if not m.market_book_release(sym):
                out["symbols"][sym]["book"]["release_error"] = m.last_error()[0]


def self_test():
    from types import SimpleNamespace as N
    import unittest
    class Tests(unittest.TestCase):
        def test_guard(self):
            terminal = lambda: N(connected=True, path=str(pathlib.PureWindowsPath(TERMINAL).parent))
            approved = N(account_info=lambda:N(server=SERVER,trade_mode=0),terminal_info=terminal,ACCOUNT_TRADE_MODE_DEMO=0)
            guard(approved)
            for server, mode in ((SERVER,2), ("Other-DEMO",0)):
                approved.account_info = lambda:N(server=server, trade_mode=mode)
                with self.assertRaises(RuntimeError):
                    guard(approved)
        def test_path(self):
            m=N(account_info=lambda:N(server=SERVER,trade_mode=0), terminal_info=lambda:N(connected=True,path=r"C:\Other"),ACCOUNT_TRADE_MODE_DEMO=0)
            with self.assertRaises(RuntimeError):
                guard(m)
        def test_flags_and_order(self):
            def row(t,bits):
                return dict(zip(FIELDS,(t//1000,t,100,101,100,3,3.0,bits)))
            r=digest_rows([row(1000,2),row(1000,24|32),row(1001,24|32|64),
                           row(1000,64),row(2000,0)],(2,4,8,16,32,64),1000,2000)
            self.assertEqual(r["status"],"REVIEW")
            self.assertEqual([r["counts"][k] for k in ("rows","buy_flag","unknown_or_conflicting","side_without_last_volume","outside_half_open","same_ms_adjacent","reordered")],[4,1,1,1,1,1,1])
        def test_book(self):
            e=lambda kind,price:N(type=kind,price=price,volume=2,volume_dbl=2.0)
            self.assertEqual(book_summary([e(1,101),e(2,100)],{1},{2}),("two_sided",2))
            self.assertEqual(book_summary([e(1,99),e(2,100)],{1},{2}),("crossed",2))
            self.assertEqual(book_summary([e(3,99)],{1},{2}),("invalid_level",1))
            self.assertEqual(book_summary([],{1},{2}),("empty",None))
    return unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(Tests)).wasSuccessful()


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--self-test", action="store_true")
    p.add_argument("--output", type=pathlib.Path)
    p.add_argument("--samples", type=int, default=60)
    p.add_argument("--interval", type=float, default=0.5)
    args=p.parse_args()
    if args.self_test:
        return 0 if self_test() else 1
    if args.output is None or not 1<=args.samples<=120 or not 0.2<=args.interval<=2 or args.samples*args.interval>65:
        p.error("provide --output and a bounded sample")
    import MetaTrader5 as m
    try:
        if not m.initialize(TERMINAL, timeout=12000, portable=True):
            raise RuntimeError("MT5_INIT_FAILED_CODE_"+str(m.last_error()[0]))
        result=run(m,args.samples,args.interval)
    except RuntimeError as e:
        result={"status":"BLOCKED","reason":str(e)}
    finally:
        m.shutdown()
    with args.output.open("x",encoding="utf-8") as f:
        json.dump(result,f,ensure_ascii=True,allow_nan=False,indent=2)
    print(result["status"])
    return 0 if result["status"]=="OBSERVATION_ONLY" else 2


if __name__=="__main__":
    raise SystemExit(main())
