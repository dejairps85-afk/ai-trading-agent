"""Candidate channel replay, not certified wire semantics."""
from decimal import Decimal
from .umdf_mbo_candidate import normalize_offer

def replay_book(book, sid, symbol, boundary, packets, expected_date):
    """Packets are (channel sequence, decoded message or None).
    Include every channel packet, even those without target updates.
    """
    previous=boundary
    tick=Decimal("5" if symbol.startswith("WIN") else "0.5")
    for sequence,message in packets:
        try:
            if type(sequence) is not int or sequence!=(previous+1)%2**32:
                raise ValueError("Channel sequence discontinuity")
            updates=[]
            trades=[]
            if message is not None:
                if str(message.get("SendingTime"))[:8]!=expected_date:
                    raise ValueError("Incremental date mismatch")
                for entry in message.get("MDEntries",()):
                    if entry.get("SecurityID")!=sid: continue
                    kind=entry.get("MDEntryType")
                    if kind in ("0","1"):
                        updates.append(normalize_offer(entry,tick_size=tick,
                            side_codes={"0":"buy","1":"sell"},
                            action_codes={0:"add",1:"change",2:"delete"}))
                    elif kind=="2":
                        trades.append(entry)
            if updates:
                book.apply(updates)
            previous=sequence
        except Exception:
            book.valid=False
            raise
        yield dict(sequence=sequence,updates=len(updates),trades=len(trades),
                   wire_sequence_verified=False,training_approved=False,live_approved=False)
