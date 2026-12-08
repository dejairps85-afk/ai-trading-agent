"""Causal temporal features using B3 message sending time, not execution timestamps."""
from datetime import datetime
from fractions import Fraction
from bisect import bisect_left
WINDOWS=(50,100,250,500,1000)
def timestamp(s):
    if not isinstance(s,str) or len(s)!=17 or not s.isdigit(): raise ValueError("Missing millisecond SendingTime")
    d=datetime.strptime(s,"%Y%m%d%H%M%S%f")
    return ((d.toordinal()*24+d.hour)*60+d.minute)*60000+d.second*1000+d.microsecond//1000

def features(rows):
    times=[timestamp(r["sending_time"]) for r in rows]
    if times!=sorted(times): raise ValueError("Timestamp regression")
    out=[]
    for i,r in enumerate(rows):
        # Exclude entire current packet; earlier packets at same timestamp are allowed.
        end=times[i]
        j=i
        while j and rows[j-1]["sequence"]==r["sequence"]: j-=1
        vec=[]
        for w in WINDOWS:
            a=min(j,bisect_left(times,end-w,0,j))
            rs=rows[a:j]
            q=sum(x["quantity"] for x in rs)
            b=sum(x["quantity"] for x in rs if x["inferred_side"]=="buy")
            s=sum(x["quantity"] for x in rs if x["inferred_side"]=="sell")
            vec.extend((b,s,Fraction(b-s,max(1,q)),Fraction(len(rs)*1000,w),Fraction(q*1000,w)))
        out.append(tuple(vec))
    return out

def self_test():
    def row(t,seq,side):
        return dict(sending_time="20261015123945"+t,sequence=seq,quantity=10,inferred_side=side)
    r=[row("000",1,"buy"),row("049",2,"sell"),row("049",2,"buy"),row("100",3,"buy")]
    f=features(r)
    assert f[0]==(0,)*25
    assert f[1]==f[2]
    assert f[1][:3]==(10,0,1)
    assert f[3][:3]==(0,0,0)
    assert f[3][5:8]==(20,10,Fraction(1,3))
if __name__=="__main__": self_test()
