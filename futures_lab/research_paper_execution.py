"""Research-only single-position simulator using integer tick prices."""
class PaperPosition:
    def __init__(self, *, side, bid, ask, quantity, stop_ticks, gain_ticks,
                 breakeven_trigger, trailing_trigger, trailing_offset,
                 tick_value_cents, cost_cents, slippage_ticks=1):
        values=(bid,ask,quantity,stop_ticks,gain_ticks,breakeven_trigger,
                trailing_trigger,trailing_offset,tick_value_cents,cost_cents,slippage_ticks)
        if any(type(v) is not int for v in values) or min(values[:9])<=0 or min(values[9:])<0 or bid>=ask or side not in ('buy','sell'):
            raise ValueError('invalid paper configuration')
        self.sign=1 if side=='buy' else -1
        self.entry=(ask if self.sign==1 else bid)+self.sign*slippage_ticks
        self.quantity=quantity
        self.stop=-stop_ticks
        self.gain=gain_ticks
        self.be=breakeven_trigger
        self.trigger=trailing_trigger
        self.offset=trailing_offset
        self.value=tick_value_cents
        self.cost=cost_cents
        self.slip=slippage_ticks
        self.peak=0
        self.closed=False

    def observe(self,bid,ask):
        if self.closed:
            raise ValueError('position already closed')
        if type(bid) is not int or type(ask) is not int or not 0<bid<ask:
            raise ValueError('invalid quote')
        exit_price=(bid if self.sign==1 else ask)-self.sign*self.slip
        move=self.sign*(exit_price-self.entry)
        reason='gain' if move>=self.gain else 'stop' if move<=self.stop else None
        if reason:
            self.closed=True
            return dict(reason=reason,exit_price=exit_price,
                        net_cents=self.quantity*(move*self.value-self.cost),
                        live_approved=False)
        self.peak=max(self.peak,move)
        if self.peak>=self.be:
            self.stop=max(self.stop,0)
        if self.peak>=self.trigger:
            self.stop=max(self.stop,self.peak-self.offset)
        return None
