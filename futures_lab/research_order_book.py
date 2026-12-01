"""Synthetic order-book core; not a certified B3 protocol adapter."""
from decimal import Decimal

class ResearchBook:
    def __init__(self):
        self.orders = {}
        self.sequence = None
        self.valid = False

    def reset(self, sequence, orders):
        self.valid = False
        staged = {}
        for oid, side, price, qty in orders:
            price = Decimal(str(price))
            if oid in staged or side not in ('bid','ask') or not price.is_finite() or price <= 0 or type(qty) is not int or qty <= 0:
                raise ValueError('invalid snapshot')
            staged[oid] = (side, price, qty)
        self.orders = staged
        self.sequence = sequence
        self.valid = True

    def apply(self, sequence, action, oid, side=None, price=None, qty=None):
        if not self.valid or sequence != self.sequence + 1:
            self.valid = False
            raise ValueError('sequence gap; snapshot required')
        try:
            if action == 'add':
                if oid in self.orders or side not in ('bid','ask'):
                    raise ValueError('invalid add')
                p = Decimal(str(price))
                if not p.is_finite() or p <= 0 or type(qty) is not int or qty <= 0:
                    raise ValueError('invalid price or quantity')
                self.orders[oid] = (side,p,qty)
            elif action in ('cancel','execute','modify'):
                s,p,q = self.orders[oid]
                if action == 'cancel':
                    del self.orders[oid]
                elif action == 'execute':
                    if type(qty) is not int or not 0 < qty <= q:
                        raise ValueError('invalid execution')
                    if qty == q:
                        del self.orders[oid]
                    else:
                        self.orders[oid] = (s,p,q-qty)
                else:
                    if type(qty) is not int or qty <= 0:
                        raise ValueError('invalid modification')
                    self.orders[oid] = (s,p,qty)
            else:
                raise ValueError('unknown action')
        except Exception:
            self.valid = False
            raise
        self.sequence = sequence

    def imbalance(self):
        if not self.valid:
            raise ValueError('book invalid')
        bid = sum(q for s,p,q in self.orders.values() if s == 'bid')
        ask = sum(q for s,p,q in self.orders.values() if s == 'ask')
        return Decimal(bid-ask)/Decimal(bid+ask) if bid+ask else None

    def best_quotes(self):
        if not self.valid:
            raise ValueError('book invalid')
        bid = max((p for s,p,q in self.orders.values() if s == 'bid'), default=None)
        ask = min((p for s,p,q in self.orders.values() if s == 'ask'), default=None)
        if bid is None or ask is None or bid >= ask:
            return None
        return bid, ask

    def depth_at(self, side, price):
        if not self.valid:
            raise ValueError('book invalid')
        if side not in ('bid','ask'):
            raise ValueError('invalid side')
        price = Decimal(str(price))
        return sum(q for s,p,q in self.orders.values() if s == side and p == price)
