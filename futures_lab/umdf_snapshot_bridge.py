"""Offline recovery bridge. Sequence inputs must share a documented channel domain."""
from .umdf_order_book import OrderBook

def replay_recovery(snapshot_sequence, snapshots, packets):
    """Replay complete channel packets, including packets without book updates.

    snapshots: mapping security ID to normalized orders.
    packets: iterable of (channel_sequence, updates_by_security).
    Caller must assemble complete recovery snapshots before invoking.
    """
    if type(snapshot_sequence) is not int or not 0 <= snapshot_sequence < 2**32:
        raise ValueError("Invalid recovery sequence")
    books = {}
    for sid, orders in snapshots.items():
        if type(sid) is not int or sid <= 0:
            raise ValueError("Invalid security")
        book = OrderBook()
        book.initialize(orders)
        books[sid] = book
    if not books:
        raise ValueError("Recovery snapshot required")
    previous = snapshot_sequence
    for sequence, updates in packets:
        try:
            if type(sequence) is not int or sequence != (previous + 1) % 2**32:
                raise ValueError("Channel sequence discontinuity")
            reports = {}
            for sid, changes in updates.items():
                if sid in books:
                    reports[sid] = books[sid].apply(changes)
            previous = sequence
        except Exception:
            for book in books.values():
                book.valid = False
            raise
        yield dict(sequence=sequence, reports=reports,
                   levels={sid: (book.levels("buy"), book.levels("sell"))
                           for sid, book in books.items()},
                   wire_sequence_verified=False, training_approved=False,
                   live_approved=False)
