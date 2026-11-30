"""Paper-only recovery evidence; never clears a risk halt."""
from decimal import Decimal

class ShadowRecovery:
    def __init__(self, *, min_wins, min_net):
        if type(min_wins) is not int or min_wins < 2:
            raise ValueError("Invalid minimum wins")
        if not isinstance(min_net, Decimal) or not min_net.is_finite() or min_net <= 0:
            raise ValueError("Invalid minimum net")
        self.min_wins, self.min_net = min_wins, min_net
        self.last_ns = -1
        self.wins = 0
        self.net = Decimal(0)

    def observe(self, *, net, observed_ns, direction):
        if type(observed_ns) is not int or observed_ns <= self.last_ns:
            raise ValueError("Unordered outcome")
        if type(direction) is not int or direction not in (-1, 0, 1):
            raise ValueError("Invalid direction")
        if not isinstance(net, Decimal) or not net.is_finite() or (direction == 0 and net != 0):
            raise ValueError("Invalid hypothetical net")
        self.last_ns = observed_ns
        if direction and net > 0:
            self.wins += 1
            self.net += net
        else:
            self.wins = 0
            self.net = Decimal(0)
        return dict(review_requested=self.wins >= self.min_wins and self.net >= self.min_net,
                    consecutive_wins=self.wins, shadow_net=self.net,
                    resume_approved=False, live_approved=False, mode="PAPER_ONLY")
