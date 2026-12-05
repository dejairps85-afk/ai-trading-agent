"""Explicit bounded collection of research snapshots, no scheduling or trading."""
from itertools import islice
from .brapi_history import history_url
from .brapi_client import fetch_history
from .brapi_store import save_snapshot

def collect_history(symbols, directory, *, opener=None):
    symbols=tuple(islice(symbols,13))
    if not 1<=len(symbols)<=12:
        raise ValueError("Select between one and twelve contracts")
    for symbol in symbols:
        history_url(symbol)
    if len(set(symbols))!=len(symbols):
        raise ValueError("Duplicate contract")
    completed=[]
    for symbol in symbols:
        snapshot=fetch_history(symbol,opener=opener)
        stored=save_snapshot(directory,snapshot)
        completed.append(dict(symbol=symbol,records=len(snapshot["report"]["records"]),
                              retrieved_at=snapshot["retrieved_at"],**stored))
    return dict(completed=tuple(completed),mode="PAPER_ONLY",training_approved=False)
