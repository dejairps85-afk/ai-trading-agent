"""Exploratory SuperDOM features from reconciled snapshot endpoint states."""
from collections import Counter
from fractions import Fraction
from .umdf_order_book import Order
from .umdf_ofi import ranked_ofi


def _levels(orders, depth):
    by_side={"buy":Counter(),"sell":Counter()}
    ids=set()
    for o in orders:
        if not isinstance(o,Order) or o.side not in by_side or type(o.quantity) is not int or o.quantity<=0 or type(o.ticks) is not int or o.ticks<=0 or o.order_id in ids:
            raise ValueError("Invalid order state")
        ids.add(o.order_id)
        by_side[o.side][o.ticks]+=o.quantity
    bids=tuple(sorted(by_side["buy"].items(),reverse=True)[:depth])
    asks=tuple(sorted(by_side["sell"].items())[:depth])
    if not bids or not asks or bids[0][0]>=asks[0][0]:
        raise ValueError("Two-sided uncrossed book required")
    return bids,asks


def features(before, after, *, endpoint_match, depth=5, large_level=100):
    """Endpoint OFI proxy, not event-level OFI or a trading signal."""
    if endpoint_match is not True:
        raise ValueError("Exact endpoint reconciliation required")
    if type(depth) is not int or not 1<=depth<=10 or type(large_level) is not int or large_level<=0:
        raise ValueError("Invalid feature settings")
    old,new=_levels(before,depth),_levels(after,depth)
    bids,asks=new
    bid,bq=bids[0]
    ask,aq=asks[0]
    bv=sum(q for _,q in bids)
    av=sum(q for _,q in asks)
    def wall(levels):
        return next(({"ticks":p,"quantity":q,"distance_ticks":abs(p-levels[0][0])} for p,q in levels if q>=large_level),None)
    return {"depth":depth,"best_bid_ticks":bid,"best_ask_ticks":ask,
            "spread_ticks":ask-bid,"bid_quantity":bv,"ask_quantity":av,
            "imbalance":str(Fraction(bv-av,bv+av)),
            "microprice_ticks":str(Fraction(ask*bq+bid*aq,bq+aq)),
            "bid_large_level":wall(bids),"ask_large_level":wall(asks),
            "endpoint_ofi_proxy":ranked_ofi(old,new,depth),
            "bids":bids,"asks":asks,"event_level_ofi_verified":False,
            "training_approved":False,"live_approved":False,"mode":"PAPER_ONLY"}
