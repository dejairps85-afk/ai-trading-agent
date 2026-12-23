"""Adapter contract for an independently verified, sequenced source.
No native MT5 response is an attestation. No production source is shipped.
"""
from dataclasses import dataclass
from collections import Counter
from math import isfinite
from session21 import (MINI, FULL, DAY, START, END, CLOCK_SHIFT, GlobalHealth,
                       CoverageSnapshot, Mt5ShadowRunner, require)
from qf_mt5_calibration_shadow import session_window
from qf_dol_watermark import CoverageProof


@dataclass(frozen=True)
class Interval:
    session: str
    symbol: str
    start: int
    end: int
    received: int
    segment: int
    first_seq: int
    last_seq: int
    # Per-symbol sequence numbers, trade data in original MT5 units.
    trades: tuple


class Evidence:
    """Read only from an adapter whose provenance the caller authenticated.
    The provider guarantees contiguous per-symbol sequences and completeness
    of [start,end). Recheck the exact trades used by the original paired arm.
    """
    supports_preclosure = True

    def __init__(self, runner, provider, checks, source):
        require(bool(source) and callable(provider) and callable(checks), "source")
        self.runner, self.provider, self.checks, self.source = runner, provider, checks, source
        self.last = None
        self.segment = None
        self.ends = {}
        self.consistent = 0

    def __call__(self, cutoff, now):
        r = self.runner
        try:
            window = session_window(r.session_date)
            start, end = window["start_epoch_raw"], window["end_epoch_raw"]
            require(type(cutoff) is int and type(now) is int and
                    start*1000 < cutoff <= now < min(cutoff+1000,end*1000)
                    and cutoff%10000==0 and r.shift_seconds==CLOCK_SHIFT
                    and (r.mini,r.full)==(MINI,FULL),
                    "window")
            health = self.checks()
            require(isinstance(health,GlobalHealth) and all(x is True for x in
                (health.account_ok,health.clock_ok,health.connection_ok)), "health")
            proofs, stamps, ends = {}, {}, {}
            consecutive = self.segment == r.connection_segment and self.last == cutoff-10000
            for s in (MINI,FULL):
                a = self.provider(s,cutoff-10000,cutoff)
                require(isinstance(a,Interval) and a.session==r.session_date and a.symbol==s
                    and a.segment==r.connection_segment and a.start==cutoff-10000
                    and a.end==cutoff and type(a.received) is int
                    and cutoff<=a.received<=now, "interval")
                # A documented complete interval may legitimately contain no
                # trades.  In that case last_seq == first_seq-1 and continuity
                # is still checkable at the following interval.
                require(type(a.first_seq) is int and a.first_seq>=0
                    and type(a.last_seq) is int
                    and a.last_seq-a.first_seq+1==len(a.trades), "sequence")
                if consecutive:
                    require(a.first_seq == self.ends[s]+1,"gap_between_intervals")
                ends[s]=a.last_seq
                reference=[]
                for i,(seq,trade) in enumerate(a.trades,a.first_seq):
                    require(type(seq) is int and seq==i and len(trade)==7
                        and all(type(n) in (float,int) and isfinite(n) for n in trade),
                        "invalid_trade")
                    reference.append(tuple(trade))
                used=[]
                for row in r.buffers[s]:
                    t=row["time_msc"]+CLOCK_SHIFT*1000
                    if a.start<=t<a.end and row["flags"] & (8|16|32|64):
                        require(row["time"]==row["time_msc"]//1000,"stamp")
                        used.append(Mt5ShadowRunner._key(row))
                # Two MT5 installations may return equal-timestamp trades in
                # a different order.  The producer already deduplicates by
                # multiset; coverage must require the exact same keys and
                # multiplicities, not an incidental SDK ordering.
                producer_multiset, witness_multiset = Counter(used), Counter(reference)
                if producer_multiset != witness_multiset:
                    common = producer_multiset & witness_multiset
                    missing = witness_multiset - producer_multiset
                    excess = producer_multiset - witness_multiset
                    def bounds(rows):
                        stamps = [int(row[0]) for row in rows]
                        return (min(stamps), max(stamps)) if stamps else (None, None)
                    def flags(rows):
                        return dict(Counter(int(row[6]) for row in rows))
                    def examples(counter):
                        # Compact exact keys reveal whether the divergence is
                        # at a boundary, duplicate multiplicity, price/volume
                        # or flags without weakening the multiset equality.
                        return [(list(key), count) for key, count in
                                sorted(counter.items())[:3]]
                    p_first,p_last=bounds(used)
                    w_first,w_last=bounds(reference)
                    detail=("buffer_mismatch:%s:producer=%d:witness=%d:"
                            "intersection=%d:missing=%d:excess=%d:"
                            "producer_first=%s:producer_last=%s:"
                            "witness_first=%s:witness_last=%s:"
                            "producer_flags=%s:witness_flags=%s:"
                            "missing_examples=%s:excess_examples=%s" %
                            (s,len(used),len(reference),sum(common.values()),
                             sum(missing.values()),sum(excess.values()),
                             p_first,p_last,w_first,w_last,
                             flags(used),flags(reference),
                             examples(missing),examples(excess)))
                    raise ValueError(detail)
                # Freshness comes from the authenticated receipt of complete
                # coverage, not from waiting for a later trade.  A legitimate
                # no-trade interval must still be closable on time.
                stamps[s]=a.received
                proofs[s]=CoverageProof(s,cutoff,a.received,self.source,True)
            if self.segment != r.connection_segment or self.last != cutoff-10000:
                self.consistent=0
            self.ends=ends
            self.segment,self.last=r.connection_segment,cutoff
            self.consistent+=1
            if self.consistent<3:
                self._metric("warmup")
                return CoverageSnapshot(health, evidence_status="warmup")
            self._metric("ready")
            return CoverageSnapshot(health,proofs,{},stamps,
                                    evidence_status="ready")
        except Exception as exc:
            self.last=None
            self.consistent=0
            self._metric("blocked", str(exc))
            return CoverageSnapshot(GlobalHealth(connection_ok=False),
                                    evidence_status="blocked",
                                    evidence_reason=str(exc))

    def _metric(self, status, reason=None):
        if not hasattr(self.runner, "funnel"):
            self.runner.funnel = {}
        coverage = self.runner.funnel.setdefault("coverage", {
            "calls": 0, "ready": 0, "warmup": 0, "blocked": 0,
            "blocked_by_reason": {}, "source": self.source})
        coverage["calls"] += 1
        coverage[status] += 1
        if reason:
            reasons = coverage["blocked_by_reason"]
            category = str(reason).split(":", 1)[0]
            reasons[category] = reasons.get(category, 0) + 1
            journal = getattr(self.runner, "journal", None)
            if journal is not None and hasattr(journal, "append"):
                journal.append({
                    "type": "coverage_diagnostic",
                    "status": status,
                    "reason": category,
                    "detail": str(reason)[:4096],
                })
