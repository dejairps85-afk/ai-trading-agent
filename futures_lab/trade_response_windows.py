"""Trade-only descriptive response study; no quote or execution assumptions.

Disjoint clock windows: observation, latency gap, outcome. Empty windows
are counted and not treated as unchanged prices. Trade-only outcomes are
price movements, not executable PnL or evidence of book absorption.
"""
from collections import Counter,defaultdict
from datetime import datetime

class TradeResponseStudy:
    def __init__(self, *, observation_ms=1000, latency_ms=100, horizon_ms=1000, flow_min=50):
        if any(type(v) is not int or v<=0 for v in (observation_ms,latency_ms,horizon_ms,flow_min)):
            raise ValueError("Invalid study settings")
        self.observation_us=observation_ms*1000
        self.latency_us=latency_ms*1000
        self.horizon_us=horizon_ms*1000
        self.cycle=self.observation_us+self.latency_us+self.horizon_us
        self.flow_min=flow_min
        self.anchor=None
        self.previous=None
        self.index=None
        self.obs=None
        self.future=None
        self.results=[]
        self.empty=0
        self.insufficient=0
        self.obs_first_time=self.obs_last_time=None
        self.future_first_time=self.future_last_time=None
        self.skipped=0
        self.finished=False

    def _close(self):
        if self.obs is None or self.future is None:
            self.empty+=1
            return
        if self.obs_first_time==self.obs_last_time or self.future_first_time==self.future_last_time:
            self.insufficient+=1
            return
        first,last,buy,sell,unknown,max_qty,maximum,minimum=self.obs
        delta=buy-sell
        side=1 if delta-unknown>=self.flow_min else -1 if -delta-unknown>=self.flow_min else 0
        move=last-first
        response=1 if move>0 else -1 if move<0 else 0
        pattern="weak_flow" if not side else "followed_flow" if response==side else "opposed_flow" if response==-side else "stalled_flow"
        future=self.future[1]-self.future[0]
        self.results.append(dict(window=self.index,pattern=pattern,flow=side,
            buy=buy,sell=sell,unknown=unknown,max_trade_quantity=max_qty,
            observation_move_ticks=move,observation_range_ticks=maximum-minimum,
            future_move_ticks=future,future="up" if future>0 else "down" if future<0 else "flat"))

    def add(self, stamp, price_ticks, quantity, side):
        if self.finished:raise ValueError("Study already finalized")
        if not isinstance(stamp,datetime) or stamp.utcoffset() is None or type(price_ticks) is not int or price_ticks<=0 or type(quantity) is not int or quantity<=0 or side not in ("buy","sell","unknown"):
            raise ValueError("Invalid normalized trade")
        if self.previous is not None and stamp<self.previous:raise ValueError("Time regression")
        if self.anchor is None:self.anchor=stamp
        diff=stamp-self.anchor
        us=(diff.days*86400+diff.seconds)*1000000+diff.microseconds
        idx,phase=divmod(us,self.cycle)
        if idx!=self.index:
            if self.index is not None:
                self._close()
                self.skipped+=idx-self.index-1
            self.index=idx
            self.obs=self.future=None
            self.obs_first_time=self.obs_last_time=None
            self.future_first_time=self.future_last_time=None
        if phase<self.observation_us:
            if self.obs is None:
                self.obs=[price_ticks,price_ticks,0,0,0,0,price_ticks,price_ticks]
                self.obs_first_time=stamp
            self.obs_last_time=stamp
            self.obs[1]=price_ticks
            self.obs[{"buy":2,"sell":3,"unknown":4}[side]]+=quantity
            self.obs[5]=max(self.obs[5],quantity)
            self.obs[6]=max(self.obs[6],price_ticks)
            self.obs[7]=min(self.obs[7],price_ticks)
        elif phase>=self.observation_us+self.latency_us:
            if self.future is None:
                self.future=[price_ticks,price_ticks]
                self.future_first_time=stamp
            self.future_last_time=stamp
            self.future[1]=price_ticks
        self.previous=stamp

    def finish(self):
        if self.finished:raise ValueError("Study already finalized")
        self.finished=True
        groups=defaultdict(list)
        for r in self.results:groups[(r["pattern"],r["flow"])].append(r)
        patterns=[]
        for (pattern,flow),rows in sorted(groups.items()):
            counts=Counter(r["future"] for r in rows)
            n=len(rows)
            patterns.append(dict(pattern=pattern,flow=flow,n=n,counts={k:counts[k] for k in ("up","down","flat")},frequencies={k:counts[k]/n for k in ("up","down","flat")},small_sample=n<100))
        return dict(completed_windows=len(self.results),empty_or_incomplete_windows=self.empty,
                    insufficient_distinct_timestamps=self.insufficient,fully_empty_cycles=self.skipped,terminal_cycle_excluded=self.index is not None,
                    observation_ms=self.observation_us//1000,latency_ms=self.latency_us//1000,
                    horizon_ms=self.horizon_us//1000,flow_min=self.flow_min,patterns=patterns,
                    data_kind="trade_ticks",book_verified=False,executable_pnl=False,
                    independent_sessions_verified=False,training_approved=False,live_approved=False)
