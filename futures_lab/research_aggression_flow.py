"""Research metrics for explicitly classified, ordered synthetic trades."""
from collections import deque
from fractions import Fraction

class AggressionFlow:
    def __init__(self, window=100):
        if type(window) is not int or window < 1:
            raise ValueError('invalid window')
        self.events = deque(maxlen=window)
        self.sequence = None
        self.valid = True

    def append(self, sequence, side, quantity):
        if not self.valid or type(sequence) is not int or (self.sequence is not None and sequence != self.sequence+1):
            self.valid = False
            raise ValueError('invalid sequence; new window required')
        if side not in ('buy','sell','unknown') or type(quantity) is not int or quantity <= 0:
            self.valid = False
            raise ValueError('invalid trade')
        self.events.append((side,quantity))
        self.sequence = sequence

    def metrics(self):
        if not self.valid:
            raise ValueError('invalid flow')
        buy = sum(q for s,q in self.events if s=='buy')
        sell = sum(q for s,q in self.events if s=='sell')
        unknown = sum(q for s,q in self.events if s=='unknown')
        known = buy+sell
        total = known+unknown
        streak = 0
        direction = self.events[-1][0] if self.events else 'unknown'
        if direction != 'unknown':
            for s,q in reversed(self.events):
                if s != direction:
                    break
                streak += 1
        return dict(buy=buy,sell=sell,unknown=unknown,delta=buy-sell,
                    normalized_delta=Fraction(buy-sell,known) if known else None,
                    coverage=Fraction(known,total) if total else None,
                    streak=streak,direction=direction,events=len(self.events))
