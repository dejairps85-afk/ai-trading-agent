"""Experimental causal regime features; no order routing."""
from fractions import Fraction
from collections import deque
from scripts.b3_win_temporal_features import timestamp

def regimes(rows):
    history=deque()
    result={}
    i=0
    while i<len(rows):
        r=rows[i]; t=timestamp(r["sending_time"]); seq=r["sequence"]
        j=i+1
        while j<len(rows) and rows[j]["sequence"]==seq: j+=1
        while history and history[0][0]<t-5000: history.popleft()
        # Use only prior packets, and abstain until full history exists.
        if history:
            delta=sum(q for _,q in history)
            total=sum(abs(q) for _,q in history)
            pressure=Fraction(delta,max(1,total))
            result[seq]=(pressure,1 if pressure>Fraction(1,5) else -1 if pressure<-Fraction(1,5) else 0)
        else: result[seq]=(Fraction(0),0)
        for x in rows[i:j]:
            side=x["inferred_side"]
            history.append((t,x["quantity"]*(1 if side=="buy" else -1 if side=="sell" else 0)))
        i=j
    return result

def self_test():
    rows=[dict(sending_time="20261015123945000",sequence=1,quantity=10,inferred_side="buy"),dict(sending_time="20261015123945001",sequence=2,quantity=100,inferred_side="sell")]
    r=regimes(rows)
    assert r[1]==(0,0) and r[2]==(1,1)
if __name__=="__main__": self_test()
