#!/usr/bin/env python3
"""QF-019 independent F0/F3 replay, based on QF-013 Modo=1 (no orders).

Inputs are closed one-minute candles with separate native-equivalent buy and
sell aggression from an authorized source; neither OHLCV nor total volume
can provide these fields. The caller must verify provenance and parity.
This conservative mirror invalidates gaps and malformed context rather than
using the prior five array rows. It emits neither simulated fills nor P&L.
Reference NTSL blob: 7ec4447c3f6c989667278c82ad0fc9ad9d075e80.
"""
import re
import sys
from collections import defaultdict, deque
from dataclasses import dataclass
from datetime import datetime, time, timedelta
from decimal import Decimal as D
from zoneinfo import ZoneInfo

TZ = ZoneInfo("America/Sao_Paulo")
MINUTE = timedelta(minutes=1)
START = time(9, 15)
CONTRACT = re.compile(r"(?:WIN|WDO)[FGHJKMNQUVXZ]\d{2}\Z")


@dataclass(frozen=True)
class Candle:
    timestamp: datetime
    contract: str
    open: D
    high: D
    low: D
    close: D
    buy: D | None
    sell: D | None


@dataclass(frozen=True)
class Signal:
    timestamp: datetime
    contract: str
    base: int | None
    filtered: int | None
    coverage: str


def _minute(stamp):
    if not isinstance(stamp, datetime) or stamp.utcoffset() is None:
        raise ValueError("explicit timezone required")
    local = stamp.astimezone(TZ)
    if stamp.utcoffset() != local.utcoffset() or local.second or local.microsecond:
        raise ValueError("explicit Sao Paulo minute required")
    return local


def _is_nonnegative_decimal(value):
    return isinstance(value, D) and value.is_finite() and value >= 0


def replay(candles):
    """Yield one record per row, in input order; preserve contract and local day.

    Chronological order is required per contract. The source must declare the
    input start and must not fill missing minutes artificially. Signal parity
    and eligibility are separate from the benchmark's execution-time window.
    """
    history, last = defaultdict(lambda: deque(maxlen=5)), {}
    for row in candles:
        stamp = _minute(row.timestamp)
        if not isinstance(row.contract, str) or not CONTRACT.fullmatch(row.contract):
            raise ValueError("specific WIN/WDO expiry required")
        prices = row.open, row.high, row.low, row.close
        if (not all(_is_nonnegative_decimal(p) and p > 0 for p in prices)
                or not row.low <= min(row.open, row.close)
                or not max(row.open, row.close) <= row.high):
            raise ValueError("invalid OHLC")
        key = row.contract
        previous = last.get(key)
        if previous is not None and stamp <= previous:
            raise ValueError("duplicate or nonchronological contract timestamp")
        q = history[key]
        if (previous is None or previous.date() != stamp.date()
                or stamp - previous != MINUTE):
            q.clear()
        last[key] = stamp

        if stamp.time() < START:
            q.clear()
            yield Signal(stamp, key, None, None, "before_start")
            continue

        buyer, seller = row.buy, row.sell
        flow = (
            (buyer + seller, buyer - seller)
            if _is_nonnegative_decimal(buyer) and _is_nonnegative_decimal(seller)
            and buyer + seller > 0 else None
        )
        width = row.high - row.low
        if flow is None:
            signal = Signal(stamp, key, None, None, "no_valid_aggression")
        elif len(q) != 5:
            signal = Signal(stamp, key, None, None, "insufficient_contiguous_history")
        elif any(pair is None for pair, _ in q):
            signal = Signal(stamp, key, None, None, "invalid_aggression_in_history")
        else:
            volume_sum = sum(pair[0] for pair, _ in q)
            width_sum = sum(w for _, w in q)
            if width_sum <= 0:
                signal = Signal(stamp, key, None, None, "no_history_price_range")
            else:
                total, delta = flow
                side = 1 if delta * 5 >= total else -1 if -delta * 5 >= total else 0
                base = side if side and all(side * xy[1] > 0 for xy, _ in list(q)[-2:]) else 0
                liquid = total * 4 >= volume_sum          # >= 1.25x preceding mean
                response = width > 0 and base * (row.close - row.open) * 2 >= width
                not_wide = width > 0 and width * 5 <= width_sum * 2
                signal = Signal(stamp, key, base, base if liquid and response and not_wide else 0, "ok")
        q.append((flow, width))
        yield signal


def self_test():
    import unittest
    from dataclasses import replace

    class TestMirror(unittest.TestCase):
        def rows(self, side=1, contract="WINZ26", day=11):
            t = datetime(2026, 12, day, 12, 43, tzinfo=TZ)
            b, s = (D(6), D(4)) if side == 1 else (D(4), D(6))
            oo, cl = (D(100), D(105)) if side == 1 else (D(105), D(100))
            rows = [Candle(t+i*MINUTE, contract, oo, D(110), D(100), cl, b, s)
                    for i in range(5)]
            b, s = (D("7.5"), D(5)) if side == 1 else (D(5), D("7.5"))
            rows.append(Candle(t+5*MINUTE, contract, oo, D(110), D(100), cl, b, s))
            return rows

        def test_thresholds_buy_and_sell(self):
            for side in (-1, 1):
                res = list(replay(self.rows(side)))
                self.assertTrue(all(x.base is None for x in res[:5]))
                self.assertEqual((res[-1].base, res[-1].filtered), (side, side))

        def test_reject_not_reverse(self):
            rows = self.rows()
            rows[-1] = replace(rows[-1], close=D(100))
            x = list(replay(rows))[-1]
            self.assertEqual((x.base, x.filtered, x.coverage), (1, 0, "ok"))

        def test_explicit_valid_zero(self):
            rows = self.rows()
            rows[-1] = replace(rows[-1], buy=D(10), sell=D(10))
            x = list(replay(rows))[-1]
            self.assertEqual((x.base, x.filtered, x.coverage), (0, 0, "ok"))

        def test_gap_is_not_zero(self):
            rows = self.rows()
            x = list(replay(rows[:3] + rows[4:]))[-1]
            self.assertIsNone(x.base)
            self.assertEqual(x.coverage, "insufficient_contiguous_history")

        def test_missing_native_aggression(self):
            rows = self.rows()
            rows[1] = replace(rows[1], buy=None)
            x = list(replay(rows))[-1]
            self.assertIsNone(x.filtered)
            self.assertEqual(x.coverage, "invalid_aggression_in_history")

        def test_contracts_and_days_do_not_mix(self):
            one = self.rows()
            other = self.rows(contract="WING27")
            other = other[:1] + other[2:]
            rows = sorted(one+other+self.rows(day=14)[:1], key=lambda x: x.timestamp)
            got = list(replay(rows))
            self.assertEqual([x.contract for x in got if x.filtered == 1], ["WINZ26"])
            self.assertEqual(got[-1].coverage, "insufficient_contiguous_history")

        def test_future_change_does_not_change_past(self):
            rows = self.rows()
            last = replace(rows[-1], timestamp=rows[-1].timestamp+MINUTE, buy=D(1000))
            self.assertEqual(list(replay(rows+[last]))[:-1], list(replay(rows)))

        def test_duplicate_invalid_timestamp_and_continuous_contract(self):
            rows = self.rows()
            for malformed in (
                rows + rows[-1:],
                [replace(rows[0], timestamp=rows[0].timestamp.replace(tzinfo=None))],
                [replace(rows[0], timestamp=rows[0].timestamp.replace(second=1))],
                [replace(rows[0], contract="WINFUT")],
            ):
                with self.assertRaises(ValueError):
                    list(replay(malformed))

        def test_before_start_cannot_warm_first_bar(self):
            rows = self.rows()
            start = rows[0].timestamp.replace(hour=9, minute=10)
            got = list(replay([replace(r, timestamp=start+i*MINUTE) for i,r in enumerate(rows)]))
            self.assertEqual([r.coverage for r in got[:5]], ["before_start"]*5)
            self.assertEqual(got[-1].coverage, "insufficient_contiguous_history")

    return unittest.TextTestRunner(verbosity=2).run(
        unittest.defaultTestLoader.loadTestsFromTestCase(TestMirror)
    ).wasSuccessful()


if __name__ == "__main__":
    if sys.argv[1:] != ["--self-test"]:
        raise SystemExit("Usage: qf019_causal_signal_reference.py --self-test (synthetic only)")
    raise SystemExit(0 if self_test() else 1)
