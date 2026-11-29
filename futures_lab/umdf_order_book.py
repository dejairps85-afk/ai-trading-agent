"""Normalized offline MBO book; wire mapping is not yet validated."""
from dataclasses import dataclass

@dataclass(frozen=True)
class Order:
    order_id: int | str
    side: str
    ticks: int
    quantity: int

@dataclass(frozen=True)
class DeleteOrder:
    order_id: int | str
    side: str

class OrderBook:
    def __init__(self,max_orders=100000):
        if type(max_orders) is not int or max_orders<=0:
            raise ValueError("Invalid capacity")
        self.max_orders=max_orders
        self.valid=False
        self._orders={}

    @staticmethod
    def _valid_id(value):
        return (type(value) is int and value>0) or (type(value) is str and 0<len(value)<=128 and value.isascii() and all(33<=ord(c)<=126 for c in value))

    @staticmethod
    def _validate(order):
        if not isinstance(order,Order) or order.side not in ("buy","sell") or not OrderBook._valid_id(order.order_id) or any(type(v) is not int or v<=0 for v in (order.ticks,order.quantity)):
            raise ValueError("Invalid order")

    def initialize(self,orders):
        self.valid=False
        pending={}
        for order in orders:
            self._validate(order)
            if order.order_id in pending or len(pending)>=self.max_orders:
                raise ValueError("Duplicate order or capacity exceeded")
            pending[order.order_id]=order
        self._orders=pending
        self.valid=True

    def apply(self,updates):
        if not self.valid:
            raise RuntimeError("Snapshot required")
        pending=self._orders.copy()
        changes={side:dict(added=0,removed=0,increased=0,decreased=0,repriced_out=0,repriced_in=0) for side in ('buy','sell')}
        try:
            for action,order in updates:
                if action=="delete" and isinstance(order,DeleteOrder):
                    if not self._valid_id(order.order_id) or order.side not in ("buy","sell"):
                        raise ValueError("Invalid deletion identity")
                    previous=pending.get(order.order_id)
                    if previous is None or previous.side!=order.side:
                        raise ValueError("Unknown order or side mismatch")
                    changes[previous.side]['removed']+=previous.quantity
                    del pending[order.order_id]
                    continue
                self._validate(order)
                exists=order.order_id in pending
                if action=="add" and not exists:
                    changes[order.side]["added"]+=order.quantity
                    pending[order.order_id]=order
                elif action=="change" and exists and pending[order.order_id].side==order.side:
                    previous=pending[order.order_id]
                    if previous.ticks!=order.ticks:
                        changes[order.side]["repriced_out"]+=previous.quantity
                        changes[order.side]["repriced_in"]+=order.quantity
                    else:
                        delta=order.quantity-previous.quantity
                        changes[order.side]["increased"]+=max(delta,0)
                        changes[order.side]["decreased"]+=max(-delta,0)
                    pending[order.order_id]=order
                elif action=="delete" and exists and pending[order.order_id]==order:
                    changes[order.side]["removed"]+=order.quantity
                    del pending[order.order_id]
                else:
                    raise ValueError("Invalid order transition")
                if len(pending)>self.max_orders:
                    raise ValueError("Capacity exceeded")
        except Exception:
            self.valid=False
            raise
        self._orders=pending
        return dict(changes=changes,execution_attribution_verified=False,mode='PAPER_ONLY',training_approved=False)

    def levels(self,side):
        if not self.valid:
            raise RuntimeError("Book invalid")
        if side not in ("buy","sell"):
            raise ValueError("Invalid side")
        totals={}
        for order in self._orders.values():
            if order.side==side:
                totals[order.ticks]=totals.get(order.ticks,0)+order.quantity
        return tuple(sorted(totals.items(),reverse=side=="buy"))
