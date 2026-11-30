"""Experimental tabular Q-learning; caller supplies validated simulated transitions."""
from fractions import Fraction
from decimal import Decimal

class QAgent:
    actions=(0,-1,1)
    def __init__(self, *, alpha=Fraction(1,5), gamma=Fraction(9,10), max_states=10000):
        if not isinstance(alpha,Fraction) or not 0<alpha<=1 or not isinstance(gamma,Fraction) or not 0<=gamma<1:
            raise ValueError("Invalid learning policy")
        if type(max_states) is not int or max_states<=0:
            raise ValueError("Invalid state limit")
        self.alpha,self.gamma,self.max_states=alpha,gamma,max_states
        self._q={}
    def _state(self,state):
        if not isinstance(state,tuple) or not 1<=len(state)<=16 or any(type(v) is not int or abs(v)>10000 for v in state):
            raise ValueError("Expected bounded discrete state")
    def values(self,state):
        self._state(state)
        return tuple(self._q.get(state,{}).get(a,Fraction(0)) for a in self.actions)
    def decide(self,state):
        values=self.values(state)
        return self.actions[values.index(max(values))]
    def update(self,state,action,reward,next_state,*,terminal=False):
        self._state(state)
        self._state(next_state)
        if type(action) is not int or action not in self.actions or type(terminal) is not bool:
            raise ValueError("Invalid transition")
        if not isinstance(reward,Decimal) or not reward.is_finite() or abs(reward)>1000000:
            raise ValueError("Invalid reward")
        if state not in self._q and len(self._q)>=self.max_states:
            raise ValueError("State capacity reached")
        old=self.values(state)[self.actions.index(action)]
        target=Fraction(reward)+(0 if terminal else self.gamma*max(self.values(next_state)))
        value=old+self.alpha*(target-old)
        self._q.setdefault(state,{})[action]=value
        return dict(value=value,mode="PAPER_ONLY",live_approved=False)
