"""Adapter contract for an independently verified, sequenced source.
No native MT5 response is an attestation. No production source is shipped.
"""
from dataclasses import dataclass
from math import isfinite
from session21 import (MINI, FULL, DAY, START, END, CLOCK_SHIFT, GlobalHealth,
                       CoverageSnapshot, Mt5ShadowRunner, require)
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
            require(type(cutoff) is int and type(now) is int and
                    START*1000 < cutoff <= now < min(cutoff+1000,END*1000)
                    and cutoff%10000==0 and r.shift_seconds==CLOCK_SHIFT
                    and r.session_date==DAY and (r.mini,r.full)==(MINI,FULL),
                    "window")
            health = self.checks()
            require(isinstance(health,GlobalHealth) and all(x is True for x in
                (health.account_ok,health.clock_ok,health.connection_ok)), "health")
            proofs, stamps, ends = {}, {}, {}
            consecutive = self.segment == r.connection_segment and self.last == cutoff-10000
            for s in (MINI,FULL):
                a = self.provider(s,cutoff-10000,cutoff)
                require(isinstance(a,Interval) and a.session==DAY and a.symbol==s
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
                require(used==reference,"buffer_mismatch")
                stamp=r.watermarks_msc[s]+CLOCK_SHIFT*1000
                require(cutoff<=stamp<=now,"stale")
                stamps[s]=stamp
                proofs[s]=CoverageProof(s,cutoff,a.received,self.source,True)
            if self.segment != r.connection_segment or self.last != cutoff-10000:
                self.consistent=0
            self.ends=ends
            self.segment,self.last=r.connection_segment,cutoff
            self.consistent+=1
            if self.consistent<3:
                return CoverageSnapshot(health)
            return CoverageSnapshot(health,proofs,{},stamps)
        except Exception:
            self.last=None
            self.consistent=0
            return CoverageSnapshot(GlobalHealth(connection_ok=False))
