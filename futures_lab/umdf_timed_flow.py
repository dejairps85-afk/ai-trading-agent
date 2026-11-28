"""Experimental fixed-window flow; timestamps must be verified by caller."""
from .umdf_flow import aggregate_flow

def timed_flow(records, *, window_ns, side_mapping, max_records=100000):
    if type(window_ns) is not int or window_ns<=0 or type(max_records) is not int or max_records<=0:
        raise ValueError("Invalid limits")
    groups={}
    seen=set()
    previous=-1
    for index,(stamp,trade,side) in enumerate(records):
        if index>=max_records:
            raise ValueError("Record limit exceeded")
        if type(stamp) is not int or stamp<0 or stamp<previous:
            raise ValueError("Invalid timestamp order")
        previous=stamp
        identity=(trade.security_id,trade.trade_id)
        if identity in seen:
            raise ValueError("Duplicate trade across windows")
        seen.add(identity)
        start=stamp//window_ns*window_ns
        key=(start,trade.symbol,trade.security_id)
        groups.setdefault(key,[]).append((trade,side))
    return tuple((start,start+window_ns,symbol,sid,
                  aggregate_flow(groups[(start,symbol,sid)],side_mapping=side_mapping)[symbol])
                 for start,symbol,sid in sorted(groups))
