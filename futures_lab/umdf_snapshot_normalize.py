"""Candidate snapshot conversion, without certifying channel or session."""
from decimal import Decimal
import re
from .umdf_mbo_candidate import normalize_offer
from .umdf_order_book import OrderBook

def snapshot_book(message, symbols, expected_date):
    sid=message["SecurityID"]
    symbol=symbols.get(str(sid))
    if not symbol or not re.fullmatch(r"(WIN[GJMQVZ]|WDO[FGHJKMNQUVXZ])[0-9]{2}",symbol):
        raise ValueError("Not a mapped WIN/WDO contract")
    if str(message.get("SendingTime"))[:8]!=expected_date:
        raise ValueError("Snapshot date mismatch")
    boundary=message["LastMsgSeqNumProcessed"]
    if type(boundary) is not int or not 0<=boundary<2**32:
        raise ValueError("Invalid boundary")
    tick=Decimal("5" if symbol.startswith("WIN") else "0.5")
    orders=[]
    for entry in message["MDEntries"]:
        if entry.get("MDEntryType") not in ("0","1"): continue
        if str(entry.get("MDEntryDate"))!=expected_date:
            raise ValueError("Offer date mismatch")
        _,order=normalize_offer({**entry,"MDUpdateAction":0},tick_size=tick,
            side_codes={"0":"buy","1":"sell"},action_codes={0:"add"})
        orders.append(order)
    book=OrderBook(max_orders=250000)
    book.initialize(orders)
    return sid,symbol,boundary,book
