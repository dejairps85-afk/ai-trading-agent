"""Normalized event replay; inferred side is never exchange-certified."""
from .umdf_sequenced_book import SequencedBook

def align_pretrade(events, *, security_id, max_age_ns):
    if type(max_age_ns) is not int or max_age_ns <= 0:
        raise ValueError("Invalid book age")
    book = SequencedBook(security_id)
    previous = -1
    asof = None
    seen = set()
    for stamp, kind, sid, sequence, payload in events:
        if type(stamp) is not int or stamp < 0 or stamp < previous or sid != security_id:
            raise ValueError("Invalid event order or instrument")
        previous = stamp
        if kind == "snapshot":
            book.initialize(sid, sequence, payload)
            asof = stamp
        elif kind == "update":
            book.apply(sid, sequence, payload)
            asof = stamp
        elif kind == "trade":
            trade_id, ticks, quantity = payload
            if not trade_id or trade_id in seen or any(type(v) is not int or v <= 0 for v in (ticks, quantity)):
                raise ValueError("Invalid or duplicate trade")
            seen.add(trade_id)
            if asof is None or not 0 < stamp-asof <= max_age_ns:
                raise ValueError("Missing, stale or ambiguous pretrade book")
            metrics = book.metrics()
            side = "buy" if ticks == metrics.ask_ticks else "sell" if ticks == metrics.bid_ticks else "unknown"
            yield dict(trade_id=trade_id, security_id=sid, timestamp_ns=stamp,
                       book_asof_ns=asof, ticks=ticks, quantity=quantity,
                       metrics=metrics, inferred_side=side,
                       aggressor_verified=False, wire_sequence_verified=False,
                       training_approved=False)
        else:
            raise ValueError("Unknown event type")
