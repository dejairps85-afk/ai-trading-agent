"""Exploratory joint trade and liquidity window using one guarded book."""
from .umdf_timed_liquidity import timed_liquidity_context
from .umdf_windows import close_window

def joint_window(symbol, security_id, start_ns, end_ns, trades, updates, book,
                 *, max_book_age_ns, depth=5, **options):
    context=timed_liquidity_context(updates,book,start_ns=start_ns,end_ns=end_ns,
                                   max_book_age_ns=max_book_age_ns,depth=depth)
    window=close_window(symbol,security_id,start_ns,end_ns,trades,book,
                        book_security_id=context["window"]["security_id"],
                        book_asof_ns=context["book_asof_ns"],
                        max_book_age_ns=max_book_age_ns,depth=depth,**options)
    if window.features.liquidity!=context["book_metrics"]:
        raise ValueError("Book changed during assembly")
    return dict(trade_window=window,liquidity_context=context,
                trade_alignment_verified=False,training_approved=False,
                mode="PAPER_ONLY")
