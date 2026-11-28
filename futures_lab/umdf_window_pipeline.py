"""Offline research window assembly from externally timestamped observations."""
from .umdf_windows import close_window
from copy import deepcopy

def build_windows(records, books, *, window_ns, max_book_age_ns, max_records=100000, **options):
    if any(type(v) is not int or v<=0 for v in (window_ns,max_records)):
        raise ValueError("Invalid limits")
    groups={}
    seen=set()
    previous=-1
    for i,(stamp,trade,side) in enumerate(records):
        if i>=max_records or type(stamp) is not int or stamp<0 or stamp<previous:
            raise ValueError("Invalid record stream")
        previous=stamp
        identity=(trade.security_id,trade.trade_id)
        if identity in seen:
            raise ValueError("Duplicate trade")
        seen.add(identity)
        start=stamp//window_ns*window_ns
        groups.setdefault((start,trade.symbol,trade.security_id),[]).append((stamp,trade,side))
    snapshots={}
    for i,(stamp,symbol,sid,book) in enumerate(books):
        if i>=max_records or type(stamp) is not int or stamp<0:
            raise ValueError("Invalid snapshot stream")
        key=(stamp//window_ns*window_ns,symbol,sid)
        if key in snapshots and stamp<=snapshots[key][0]:
            raise ValueError("Unordered snapshots")
        snapshots[key]=(stamp,deepcopy(book))
    result=[]
    for key in sorted(groups):
        start,symbol,sid=key
        if key not in snapshots:
            raise ValueError("Missing book snapshot")
        stamp,book=snapshots[key]
        result.append(close_window(symbol,sid,start,start+window_ns,groups[key],book,
            book_security_id=sid,book_asof_ns=stamp,max_book_age_ns=max_book_age_ns,**options))
    return tuple(result)
