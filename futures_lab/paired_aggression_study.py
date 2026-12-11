"""Offline paired aggression study, using source-provided side only.

Separate per-symbol chronological streams, aggregate same-second events without
ordering tied timestamps. Fixed clock windows; no live execution, fills, or
source-completeness claims. Any invalid event latches failure.
"""
from collections import Counter,defaultdict
from datetime import datetime,date
from zoneinfo import ZoneInfo
import re
from .session_observer import TradeEvent

START=9*3600+15*60
END=16*3600+30*60

class Bucket:
    def __init__(self):
        self.buy=self.sell=self.unknown=self.qty=self.pq=self.n=self.max_qty=0
        self.low=self.high=None
    def add(self,p,q,side):
        setattr(self,side,getattr(self,side)+q)
        self.qty+=q;self.pq+=p*q;self.n+=1
        self.max_qty=max(self.max_qty,q)
        self.low=p if self.low is None else min(self.low,p)
        self.high=p if self.high is None else max(self.high,p)

def flow(buckets,min_qty):
    if not buckets:return "unobserved"
    buy=sum(b.buy for b in buckets);sell=sum(b.sell for b in buckets)
    unknown=sum(b.unknown for b in buckets)
    delta=buy-sell
    if delta-unknown>=min_qty:return "buy"
    if -delta-unknown>=min_qty:return "sell"
    return "uncertain"

def interval(a,b):
    if a is None or b is None:return "unobserved"
    lo=b.low-a.high;hi=b.high-a.low
    return "up" if lo>0 else "down" if hi<0 else "flat" if lo==hi==0 else "uncertain"

class PairedAggressionStudy:
    def __init__(self,*,full_symbol,mini_symbol,session_date,full_min=50,mini_min=250,max_events=6000000):
        if not re.fullmatch(r"(IND|DOL)[FGHJKMNQUVXZ][0-9]{2}",full_symbol):raise ValueError("Explicit full contract required")
        expected=("WIN" if full_symbol.startswith("IND") else "WDO")+full_symbol[3:]
        if mini_symbol!=expected:raise ValueError("Pair maturity mismatch")
        if any(type(v) is not int or v<=0 for v in (full_min,mini_min,max_events)):raise ValueError("Invalid limits")
        self.full=full_symbol;self.mini=mini_symbol;self.day=date.fromisoformat(session_date)
        self.zone=ZoneInfo("America/Sao_Paulo")
        self.full_min=full_min;self.mini_min=mini_min;self.max_events=max_events
        self.bins={s:{} for s in (self.full,self.mini)}
        self.last={};self.seen=set();self.counts=Counter()
        self.failure=None;self.closed=False

    def add(self,event):
        if self.closed or self.failure:raise RuntimeError("Study unavailable")
        try:
            if type(event) is not TradeEvent or event.symbol not in self.bins:raise ValueError("Unexpected event or contract")
            if type(event.trade_id) is not str or not event.trade_id.strip():raise ValueError("Invalid trade id")
            key=(event.symbol,event.trade_id)
            if key in self.seen:raise ValueError("Duplicate trade")
            if len(self.seen)>=self.max_events:raise ValueError("Event capacity exceeded")
            if not isinstance(event.stamp,datetime) or event.stamp.utcoffset() is None:raise ValueError("Timezone required")
            stamp=event.stamp.astimezone(self.zone)
            if stamp.date()!=self.day:raise ValueError("Session mismatch")
            if event.symbol in self.last and stamp<self.last[event.symbol]:raise ValueError("Symbol time regression")
            if type(event.price_ticks) is not int or event.price_ticks<=0 or type(event.quantity) is not int or event.quantity<=0 or event.side not in ("buy","sell","unknown"):raise ValueError("Invalid normalized trade")
            self.seen.add(key);self.last[event.symbol]=stamp;self.counts[event.symbol]+=1
            sec=stamp.hour*3600+stamp.minute*60+stamp.second
            if START<=sec<END:
                self.bins[event.symbol].setdefault(sec,Bucket()).add(event.price_ticks,event.quantity,event.side)
        except (ValueError,TypeError,AttributeError,OverflowError) as e:
            self.failure=str(e);raise

    def finish(self):
        if self.closed:raise RuntimeError("Study closed")
        self.closed=True
        valid=self.failure is None and all(self.counts[s]>0 for s in self.bins)
        groups=defaultdict(Counter);counts=Counter()
        if valid:
            full=self.bins[self.full];mini=self.bins[self.mini]
            # No final partial window: both streams must have reached beyond its end.
            def second(stamp):return stamp.hour*3600+stamp.minute*60+stamp.second
            reached=min(second(self.last[s]) for s in self.bins)
            for t in range(START+5,END-6,15):
                if t+6>=reached:break
                counts["scheduled"]+=1
                fs=flow([full[s] for s in range(t-5,t) if s in full],self.full_min)
                ms=flow([mini[s] for s in range(t-5,t) if s in mini],self.mini_min)
                result=interval(mini.get(t+1),mini.get(t+6))
                groups[(fs,ms)][result]+=1
                counts["outcome_"+result]+=1
                if fs=="unobserved":counts["full_unobserved"]+=1
                if ms=="unobserved":counts["mini_unobserved"]+=1
        return dict(full_symbol=self.full,mini_symbol=self.mini,session_date=self.day.isoformat(),
            structurally_valid=valid,failure=self.failure if self.failure else None if valid else "missing_stream",
            processed=dict(self.counts),counts=dict(counts),groups=[dict(full_flow=k[0],mini_flow=k[1],outcomes=dict(v)) for k,v in sorted(groups.items())],
            observation_seconds=5,latency_seconds=1,horizon_seconds=5,grid_seconds=15,
            full_min=self.full_min,mini_min=self.mini_min,side_source_verified=False,source_completeness_verified=False,
            publication_time_verified=False,book_verified=False,executable_pnl=False,training_approved=False,live_approved=False,order_permission=False,mode="OFFLINE_OBSERVE_ONLY")
