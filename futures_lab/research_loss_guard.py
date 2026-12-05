"""Paper-only circuit breaker; reset requires an explicit new evaluation window."""
from decimal import Decimal

class LossGuard:
    def __init__(self, *, max_consecutive_losses, max_drawdown):
        if type(max_consecutive_losses) is not int or max_consecutive_losses<1:
            raise ValueError("Invalid loss limit")
        if not isinstance(max_drawdown,Decimal) or not max_drawdown.is_finite() or max_drawdown<=0:
            raise ValueError("Invalid drawdown limit")
        self.limit=max_consecutive_losses
        self.max_drawdown=max_drawdown
        self.net=self.peak=Decimal(0)
        self.losses=0
        self.halted=False
        self.last_ns=-1

    def observe(self, *, net, observed_ns):
        if self.halted:
            raise ValueError("Guard already halted")
        if not isinstance(net,Decimal) or not net.is_finite() or type(observed_ns) is not int or observed_ns<=self.last_ns:
            raise ValueError("Invalid or unordered outcome")
        self.last_ns=observed_ns
        self.net+=net
        self.peak=max(self.peak,self.net)
        self.losses=self.losses+1 if net<0 else 0
        self.halted=self.losses>=self.limit or self.peak-self.net>=self.max_drawdown
        return dict(halted=self.halted,net=self.net,drawdown=self.peak-self.net,
            consecutive_losses=self.losses,mode="PAPER_ONLY",live_approved=False)
