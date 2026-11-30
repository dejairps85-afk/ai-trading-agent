"""Bounded single-contract trade snapshot; no execution or source authentication."""
from itertools import islice
import re
from .research_volume_profile import volume_profile
from .research_broker_flow import broker_flow
from .research_absorption_candidate import absorption_candidate

def tape_snapshot(trades, *, symbol, as_of_ns, session_start_ns, absorption_policy):
    if not isinstance(symbol,str) or not re.fullmatch(r"(WIN|WDO)[FGHJKMNQUVXZ][0-9]{2}",symbol):
        raise ValueError("Explicit contract required")
    if any(type(v) is not int for v in (as_of_ns,session_start_ns)) or not 0<=session_start_ns<=as_of_ns:
        raise ValueError("Invalid session bounds")
    rows=tuple(islice(trades,100001))
    if not 1<=len(rows)<=100000:
        raise ValueError("Invalid snapshot size")
    for contract,t,p,q,s,a in rows:
        if contract!=symbol or type(t) is not int or not session_start_ns<=t<=as_of_ns:
            raise ValueError("Mixed contract or out-of-window trade")
    profile=volume_profile((p,q,s) for _,t,p,q,s,a in rows)
    flow=broker_flow((t,q,s,a) for _,t,p,q,s,a in rows)
    cutoff=as_of_ns-absorption_policy["max_window_ns"]
    recent=tuple((t,p,q,s,a) for _,t,p,q,s,a in rows if t>=cutoff)
    absorption=absorption_candidate(recent,**absorption_policy) if recent else None
    return dict(symbol=symbol,as_of_ns=as_of_ns,session_start_ns=session_start_ns,
        last_trade_ns=rows[-1][1],trade_count=len(rows),profile=profile,flow=flow,
        absorption=absorption,book_available=False,source_authenticated=False,
        direction=None,mode="PAPER_ONLY",training_approved=False,live_approved=False)
