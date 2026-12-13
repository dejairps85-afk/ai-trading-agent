"""QuantumFlow research only: H1 ADX(14) on closed M5, strictly >22.

Caller must independently verify the chart clock and confirm M1 stamps represent
bar OPEN, then supply one contract and one local date in ascending order.
No data is loaded, no fills are modeled, and no orders can be submitted here.
"""
from dataclasses import dataclass
from datetime import datetime, time, timedelta
from math import isfinite
from zoneinfo import ZoneInfo

PERIOD = 14
LIMIT = 22.0
ZONE = ZoneInfo("America/Sao_Paulo")
ONE = timedelta(minutes=1)


@dataclass(frozen=True)
class Bar:
    start: datetime
    open: float
    high: float
    low: float
    close: float


def closed_regimes(bars, *, asof):
    """Yield (M5 close time, ADX or None, pass or None) for completed buckets.

    Each bucket needs five consecutive M1 starts. Gaps reset all warmup.
    A missing or warming-up reading is not a rejected strategy signal.
    The decision at a confirmed close can apply only after that close.
    """
    def clock(t):
        if getattr(t.tzinfo, "key", None) != ZONE.key:
            raise ValueError("Require verified America/Sao_Paulo timestamps")
        if t.second or t.microsecond:
            raise ValueError("Require timestamps aligned to a minute")
        return t

    clock(asof)
    grouped = {}
    prev = None
    day = None
    for b in bars:
        stamp = clock(b.start)
        if prev is not None and stamp <= prev:
            raise ValueError("Duplicate or non-ascending minute")
        prev = stamp
        if day is None:
            day = stamp.date()
        if stamp.date() != day:
            raise ValueError("Use a separate call per session")
        if not all(isfinite(x) for x in (b.open,b.high,b.low,b.close)):
            raise ValueError("Non-finite OHLC")
        if not (b.low <= min(b.open,b.close) <= max(b.open,b.close) <= b.high):
            raise ValueError("Invalid OHLC")
        if time(9,15) <= stamp.time() < time(14) and stamp+ONE <= asof:
            base = stamp.replace(minute=stamp.minute // 5 * 5)
            grouped.setdefault(base, []).append(b)

    prev_m5 = prev_end = adx = None
    smoothed = [0.0, 0.0, 0.0]
    dx_warmup = []
    n = 0
    if day is None:
        return
    for offset in range(0, 285, 5):
        start = datetime.combine(day, time(9,15), ZONE)+offset*ONE
        end = start + 5 * ONE
        if end > asof:
            break
        group = grouped.get(start, ())
        valid = len(group) == 5 and all(g.start == start+i*ONE for i,g in enumerate(group))
        if not valid or prev_end != start:
            prev_m5 = adx = None
            smoothed = [0.0, 0.0, 0.0]
            dx_warmup = []
            n = 0
        prev_end = end
        if not valid:
            yield end, None, None
            continue
        hi, lo, close = max(b.high for b in group),min(b.low for b in group),group[-1].close
        if prev_m5 is not None:
            ph, pl, pc = prev_m5
            up, down = hi-ph, pl-lo
            terms = (max(hi-lo,abs(hi-pc),abs(lo-pc)),
                     up if up > max(down,0) else 0,
                     down if down > max(up,0) else 0)
            n += 1
            smoothed = [s+x if n<=PERIOD else s-s/PERIOD+x for s,x in zip(smoothed,terms)]
            if n >= PERIOD:
                tr, plus, minus = smoothed
                dx = 100*abs(plus-minus)/(plus+minus) if tr and plus+minus else 0.0
                if adx is None:
                    dx_warmup.append(dx)
                    if len(dx_warmup) == PERIOD:
                        adx = sum(dx_warmup)/PERIOD
                else:
                    adx = (adx*(PERIOD-1)+dx)/PERIOD
        prev_m5 = (hi, lo, close)
        yield end, adx, adx > LIMIT if adx is not None else None


def self_test():
    import unittest
    from dataclasses import replace
    start = datetime(2026, 1, 5, 9, 15, tzinfo=ZONE)
    rows = [Bar(start+i*ONE,100+i,102+i,98+i,101+i) for i in range(285)]

    def read(data, minute=285):
        return list(closed_regimes(data,asof=start+minute*ONE))

    class Synthetic(unittest.TestCase):
        def test_trend_and_warmup(self):
            r = read(rows)
            self.assertEqual(r[26][1:],(None,None))
            self.assertEqual(r[27],(start+140*ONE,100.0,True))

        def test_flat(self):
            r = read([Bar(b.start,100,100,100,100) for b in rows])
            self.assertEqual(r[-1][1:],(0.0,False))

        def test_no_unclosed_or_future(self):
            reference = read(rows,143)
            self.assertEqual(len(reference),28)
            self.assertEqual(reference,read(rows[:143],143))
            self.assertEqual(reference,read(rows[:143]+[replace(b,high=10000) for b in rows[143:]],143))

        def test_missing_minute_resets(self):
            r = dict((t,(a,p)) for t,a,p in read(rows[:150]+rows[151:]))
            self.assertEqual(r[start+150*ONE],(100.0,True))
            self.assertEqual(r[start+155*ONE],(None,None))
            self.assertEqual(r[start+285*ONE],(None,None))

        def test_missing_whole_bucket_resets(self):
            r = dict((t,(a,p)) for t,a,p in read(rows[:150]+rows[155:]))
            self.assertEqual(r[start+155*ONE],(None,None))
            self.assertEqual(r[start+160*ONE],(None,None))

        def test_duplicate_and_order(self):
            for data in ([rows[0],rows[0]],[rows[1],rows[0]]):
                with self.assertRaises(ValueError):
                    read(data)

        def test_reject_unzoned_or_invalid_prices(self):
            for b in (replace(rows[0],start=start.replace(tzinfo=None)),
                      replace(rows[0],high=0),replace(rows[0],high=float("nan"))):
                with self.assertRaises(ValueError):
                    read([b])

        def test_no_next_session(self):
            with self.assertRaises(ValueError):
                read(rows+[replace(rows[0],start=start+timedelta(days=1))])

    return unittest.TextTestRunner(verbosity=2).run(
        unittest.defaultTestLoader.loadTestsFromTestCase(Synthetic)
    ).wasSuccessful()


if __name__ == "__main__":
    raise SystemExit(0 if self_test() else 1)
