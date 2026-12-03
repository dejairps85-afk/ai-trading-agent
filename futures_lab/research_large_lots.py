"""Offline large-lot features for full contracts; no inferred institutional identity."""
import re

def large_lots(symbol, orders, trades, threshold=50):
    if not re.fullmatch(r"(IND|DOL)[FGHJKMNQUVXZ][0-9]{2}",symbol):
        raise ValueError("Full contract required")
    if type(threshold) is not int or threshold<=0:
        raise ValueError("Invalid threshold")
    out=dict(book_buy=0,book_sell=0,trade_buy=0,trade_sell=0,trade_unknown=0)
    for side,qty in orders:
        if side not in ("buy","sell") or type(qty) is not int or qty<=0:
            raise ValueError("Invalid order")
        if qty>=threshold: out["book_"+side]+=qty
    for side,qty in trades:
        if side not in ("buy","sell","unknown") or type(qty) is not int or qty<=0:
            raise ValueError("Invalid trade")
        if qty>=threshold: out["trade_"+side]+=qty
    return out
