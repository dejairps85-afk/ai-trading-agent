"""Align normalized liquidity observations using externally supplied timestamps."""
from itertools import islice
from .umdf_liquidity_context import liquidity_context

def timed_liquidity_context(records, book, *, start_ns, end_ns, max_book_age_ns, depth=5):
    if any(type(v) is not int for v in (start_ns,end_ns,max_book_age_ns)):
        raise ValueError("Invalid time metadata")
    if not 0<=start_ns<end_ns or max_book_age_ns<0:
        raise ValueError("Invalid window bounds")
    reports=[]
    previous=start_ns
    for stamp,report in islice(records,10001):
        if type(stamp) is not int or not previous<=stamp<end_ns:
            raise ValueError("Unaligned liquidity observation")
        reports.append(report)
        previous=stamp
    if not reports or end_ns-previous>max_book_age_ns:
        raise ValueError("Missing or stale liquidity endpoint")
    context=liquidity_context(reports,book,depth=depth)
    return dict(context,start_ns=start_ns,end_ns=end_ns,book_asof_ns=previous,
                timestamp_source_verified=False,trade_alignment_verified=False)
