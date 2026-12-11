"""Join normalized liquidity history with its exact terminal book state."""
from .umdf_liquidity_window import liquidity_window
from .umdf_sequenced_book import SequencedBook

def liquidity_context(reports, book, *, depth=5):
    if not isinstance(book, SequencedBook):
        raise ValueError("Guarded book required")
    window=liquidity_window(reports)
    if (window["security_id"]!=book.security_id or
        window["snapshot_id"]!=book.snapshot_id or
        window["last_sequence"]!=book.last_sequence):
        raise ValueError("Book and window endpoint mismatch")
    metrics=book.metrics(depth=depth)
    return dict(window=window,book_metrics=metrics,depth=depth,
                trade_alignment_verified=False,training_approved=False,
                mode="PAPER_ONLY")
