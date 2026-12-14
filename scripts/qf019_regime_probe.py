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


def trend_gate(adx):
    """None means unavailable; exactly 22 fails the strict threshold."""
    return None if adx is None else adx > LIMIT


def regime_at_m1_close(readings, *, decision_close):
    """Map an independently confirmed M1 CLOSE, never its opening stamp.

    readings is keyed by M5 close for the same contract/session. A missing
    latest bucket never falls back to an older one. Entry must be later.
    """
    if getattr(decision_close.tzinfo, "key", None) != ZONE.key or decision_close.second or decision_close.microsecond:
        raise ValueError("Require a verified minute close in America/Sao_Paulo")
    bucket_close = decision_close.replace(minute=decision_close.minute // 5 * 5)
    return readings.get(bucket_close, (None, None))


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
        yield end, adx, trend_gate(adx)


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

        def test_exact_cutoff(self):
            from math import nextafter
            self.assertIsNone(trend_gate(None))
            self.assertIs(trend_gate(nextafter(22,0)),False)
            self.assertIs(trend_gate(22.0),False)
            self.assertIs(trend_gate(nextafter(22,100)),True)

        def test_m1_close_mapping(self):
            sample = {start+140*ONE:(25.0,True),start+145*ONE:(15.0,False)}
            self.assertEqual(regime_at_m1_close(sample,decision_close=start+139*ONE),(None,None))
            self.assertEqual(regime_at_m1_close(sample,decision_close=start+144*ONE),(25.0,True))
            self.assertEqual(regime_at_m1_close(sample,decision_close=start+145*ONE),(15.0,False))
            self.assertEqual(regime_at_m1_close(sample,decision_close=start+150*ONE),(None,None))

        def test_decimal_batch_reference_mixed_series(self):
            # Independent batch reference: closed-form weights, no rolling state.
            from decimal import Decimal as D, localcontext
            closes = [100 + (i%11)*2 + (i//11)*7 + (i%3)*3 for i in range(57)]
            ranges = [(x+2+i%4,x-3-i%5) for i,x in enumerate(closes)]
            sample = [Bar(start+(i*5+j)*ONE,x,hi,lo,x)
                      for i,(x,(hi,lo)) in enumerate(zip(closes,ranges)) for j in range(5)]
            pos, neg = [], []
            for (a,b),(c,d) in zip(ranges,ranges[1:]):
                rise, drop = c-a,b-d
                pos.append(D(rise if rise>0 and rise>drop else 0))
                neg.append(D(drop if drop>0 and drop>rise else 0))
            with localcontext() as ctx:
                ctx.prec = 60
                ratio = D(13)/14
                def smooth(xs, n):
                    return (sum(xs[:14],D(0))*ratio**(n-14)
                            +sum((xs[k]*ratio**(n-1-k) for k in range(14,n)),D(0)))
                dx = []
                for n in range(14,len(pos)+1):
                    p,q = smooth(pos,n),smooth(neg,n)
                    dx.append(100*abs(p-q)/(p+q) if p+q else D(0))
                expected = [float(smooth(dx,n)/14) for n in range(14,len(dx)+1)]
            actual = [adx for _,adx,_ in read(sample) if adx is not None]
            self.assertEqual(len(expected),30)
            self.assertEqual(len(actual),len(expected))
            error = max(abs(a-b) for a,b in zip(actual,expected))
            print(f"Mixed series: {len(actual)} values; max abs error={error:.3g}")
            self.assertLess(error,1e-10)

    return unittest.TextTestRunner(verbosity=2).run(
        unittest.defaultTestLoader.loadTestsFromTestCase(Synthetic)
    ).wasSuccessful()


if __name__ == "__main__":
    raise SystemExit(0 if self_test() else 1)
