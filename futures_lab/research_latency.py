"""Select hypothetical top-of-book fills, never submit orders."""
from dataclasses import dataclass
from bisect import bisect_left

@dataclass(frozen=True, slots=True)
class Quote:
    symbol: str
    timestamp_ns: int
    bid_ticks: int
    ask_ticks: int
    bid_quantity: int
    ask_quantity: int

@dataclass(frozen=True, init=False, slots=True)
class QuoteIndex:
    quotes: tuple
    timestamps: tuple
    symbol: str | None

    def __init__(self, quotes):
        rows=tuple(quotes)
        previous=-1
        symbol=rows[0].symbol if rows else None
        for q in rows:
            if q.symbol!=symbol or any(type(v) is not int for v in (q.timestamp_ns,q.bid_ticks,q.ask_ticks,q.bid_quantity,q.ask_quantity)):
                raise ValueError("Invalid quote stream")
            if q.timestamp_ns<=previous or not 0<q.bid_ticks<q.ask_ticks or min(q.bid_quantity,q.ask_quantity)<=0:
                raise ValueError("Invalid or unordered quote")
            previous=q.timestamp_ns
        object.__setattr__(self,"quotes",rows)
        object.__setattr__(self,"timestamps",tuple(q.timestamp_ns for q in rows))
        object.__setattr__(self,"symbol",symbol)

    def __iter__(self):
        return iter(self.quotes)

    def from_time(self, stamp):
        for i in range(bisect_left(self.timestamps,stamp),len(self.quotes)):
            yield self.quotes[i]

def select_fill(quotes, *, symbol, side, decision_ns, latency_ns, timeout_ns, quantity):
    if side not in ("buy","sell") or any(type(v) is not int for v in (decision_ns,latency_ns,timeout_ns,quantity)):
        raise ValueError("Invalid request")
    if min(decision_ns,latency_ns,timeout_ns)<0 or quantity<=0:
        raise ValueError("Invalid bounds")
    arrival=decision_ns+latency_ns
    if isinstance(quotes,QuoteIndex):
        if quotes.symbol is not None and quotes.symbol!=symbol:
            raise ValueError("Mixed instrument quotes")
        quotes=quotes.from_time(arrival)
    previous=-1
    for q in quotes:
        if q.symbol!=symbol:
            raise ValueError("Mixed instrument quotes")
        if any(type(v) is not int for v in (q.timestamp_ns,q.bid_ticks,q.ask_ticks,q.bid_quantity,q.ask_quantity)):
            raise ValueError("Invalid quote")
        if q.timestamp_ns<0 or q.timestamp_ns<=previous or not 0<q.bid_ticks<q.ask_ticks or min(q.bid_quantity,q.ask_quantity)<=0:
            raise ValueError("Invalid or unordered quote")
        previous=q.timestamp_ns
        if q.timestamp_ns>arrival+timeout_ns:
            return None
        if q.timestamp_ns<arrival:
            continue
        available=q.ask_quantity if side=="buy" else q.bid_quantity
        if available<quantity:
            return None
        return q.timestamp_ns,q.ask_ticks if side=="buy" else q.bid_ticks
    return None
