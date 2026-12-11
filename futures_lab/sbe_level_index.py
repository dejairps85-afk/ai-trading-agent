"""Incremental price-level index for reconciled offline order replay."""
from bisect import bisect_left, insort
from .umdf_order_book import OrderBook


class LevelIndex:
    def __init__(self, orders):
        self.valid=True
        self.orders={}
        self.totals={"buy":{},"sell":{}}
        self.prices={"buy":[],"sell":[]}
        for order in orders:
            self.replace(None,order)

    def _adjust(self, order, delta):
        totals=self.totals[order.side]
        prices=self.prices[order.side]
        p=order.ticks
        old=totals.get(p,0)
        new=old+delta
        if new<0:raise ValueError("Negative price-level quantity")
        if not old and new:insort(prices,p)
        if old and not new:
            i=bisect_left(prices,p)
            if i==len(prices) or prices[i]!=p:raise ValueError("Index mismatch")
            prices.pop(i)
            del totals[p]
        elif new:totals[p]=new

    def replace(self, previous, current):
        if not self.valid:raise ValueError("Index invalid")
        try:
            if previous is None and current is None:raise ValueError("Empty update")
            if previous is not None:
                OrderBook._validate(previous)
                if self.orders.get(previous.order_id)!=previous:raise ValueError("Previous order mismatch")
            if current is not None:
                OrderBook._validate(current)
                if previous is None and current.order_id in self.orders:raise ValueError("Duplicate order")
                if previous is not None and (current.order_id!=previous.order_id or current.side!=previous.side):raise ValueError("Order identity changed")
            if previous is not None:
                self._adjust(previous,-previous.quantity)
                del self.orders[previous.order_id]
            if current is not None:
                self._adjust(current,current.quantity)
                self.orders[current.order_id]=current
        except Exception:
            self.valid=False
            raise

    def levels(self,depth=5):
        if not self.valid or type(depth) is not int or depth<=0:raise ValueError("Invalid index or depth")
        bids=tuple((p,self.totals["buy"][p]) for p in reversed(self.prices["buy"][-depth:]))
        asks=tuple((p,self.totals["sell"][p]) for p in self.prices["sell"][:depth])
        if not bids or not asks or bids[0][0]>=asks[0][0]:raise ValueError("Two-sided uncrossed book required")
        return bids,asks

    def verify(self, orders):
        if not self.valid:raise ValueError("Index invalid")
        other=LevelIndex(orders)
        if self.orders!=other.orders or self.totals!=other.totals or self.prices!=other.prices:
            self.valid=False
            raise ValueError("Price-level index reconciliation failed")
        return True
