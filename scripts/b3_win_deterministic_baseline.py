"""Predeclared deterministic benchmark; no fitting or order routing."""
from fractions import Fraction as F

def signal(inputs, regime):
    if len(inputs)!=51: raise ValueError("Expected 51 features")
    if regime not in (-1,0,1): raise ValueError("Invalid regime")
    if not regime: return 0
    # Existing causal imbalance, persistence and normalized flow.
    if any(regime*inputs[i]<=0 for i in (9,11,16)): return 0
    return regime

def self_test():
    x=[F(0)]*51
    assert signal(x,0)==0 and signal(x,1)==0
    for i in (9,11,16): x[i]=F(1,2)
    assert signal(x,1)==1 and signal(x,-1)==0
    x=[-v for v in x]
    assert signal(x,-1)==-1 and signal(x,1)==0
    x[11]=0
    assert signal(x,-1)==0
if __name__=="__main__": self_test()
