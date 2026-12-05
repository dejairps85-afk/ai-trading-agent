"""Packet-boundary OFI, following Cont, Kukanov and Stoikov (2014).
Ranked extension is a candidate MLOFI feature, not certified event-level OFI.
"""
from fractions import Fraction

def ranked_ofi(before, after, depth=5):
    if type(depth) is not int or not 1<=depth<=10:
        raise ValueError("Invalid depth")
    result=[]
    for i in range(depth):
        if any(len(side)<=i for state in (before,after) for side in state):
            result.append(None)
            continue
        (bp,bq),(ap,aq)=before[0][i],before[1][i]
        (bn,bv),(an,av)=after[0][i],after[1][i]
        bid=(bv if bn>=bp else 0)-(bq if bn<=bp else 0)
        ask=(av if an<=ap else 0)-(aq if an>=ap else 0)
        result.append(bid-ask)
    return tuple(result)

def normalized_ofi(before,after,depth=5):
    values=ranked_ofi(before,after,depth)
    return tuple(None if v is None else Fraction(2*v,sum(state[side][i][1] for state in (before,after) for side in (0,1))) for i,v in enumerate(values))
