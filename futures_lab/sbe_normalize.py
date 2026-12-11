"""Offline normalization of audited B3 SBE revision 17 fixed fields.

Wire types verified in run 48455321123. No snapshot, sequence, order lifecycle,
production provenance or training approval is implied by normalization.
"""
from decimal import Decimal

NULL_INT64 = -(1 << 63)
SIDES = {48: "buy", 49: "sell"}  # MDEntryType ASCII '0'/'1'
ACTIONS = {0: "add", 1: "change"}  # other actions need dedicated handling
AGGRESSORS = {0: None, 1: "buy", 2: "sell"}


def signed64(raw, *, optional=False):
    if type(raw) is not int or not 0 <= raw < 1 << 64:
        raise ValueError("Invalid uint64 wire bits")
    value = raw if raw < 1 << 63 else raw - (1 << 64)
    if value == NULL_INT64:
        if optional:
            return None
        raise ValueError("Null mandatory field")
    return value


def _positive_id(value):
    if type(value) is not int or not 0 < value < (1 << 64)-1:
        raise ValueError("Invalid identifier")
    return value


def _quantity(raw, *, optional=False, positive=False):
    q = signed64(raw, optional=optional)
    if q is not None and (q < 0 or positive and q == 0):
        raise ValueError("Invalid quantity")
    return q


def _enum(mapping, value):
    if type(value) is not int or value not in mapping:
        raise ValueError("Unsupported enum")
    return mapping[value]


def normalize(event, *, tick_size):
    """Return normalized exploratory event; do not mutate an order book."""
    if not isinstance(tick_size, Decimal) or not tick_size.is_finite() or tick_size <= 0:
        raise ValueError("Exact positive tick_size required")
    template = event.get("template_id")
    if type(template) is not int or template not in (50, 51, 53, 55):
        raise ValueError("Unsupported template")
    price_mantissa = signed64(event["price_raw"], optional=template in (50,51))
    price = Decimal(price_mantissa).scaleb(-4) if price_mantissa is not None else None
    ticks = None
    if price is not None:
        # Integer ratio avoids Decimal context rounding near tick boundaries.
        pn,pd=price.as_integer_ratio()
        tn,td=tick_size.as_integer_ratio()
        ticks,remainder=divmod(pn*td,pd*tn)
        if remainder or ticks <= 0:
            raise ValueError("Price outside positive tick grid")
    if template != 51 and ticks is None:
        raise ValueError("Price required for this event")
    out = {"template_id":template,"security_id":_positive_id(event["security_id"]),
           "price":price,"ticks":ticks,
           "quantity":_quantity(event["quantity_raw"],positive=template in (50,53,55)),
           "report_sequence":event["report_sequence"],
           "transaction_time_ns":event["transaction_time_ns"],
           "mode":"PAPER_ONLY","book_continuity_verified":False,
           "training_approved":False,"live_approved":False}
    if template in (50,51):
        out.update(side=_enum(SIDES,event["entry_type"]),order_id=_positive_id(event["order_id"]),
                   action=_enum(ACTIONS,event["update_action"]) if template==50 else "delete")
        if template==50:
            out["previous_quantity"]=_quantity(event["previous_quantity_raw"],optional=True)
    elif template==53:
        out.update(action="trade",trade_id=event["trade_id"],trade_date_raw=event["trade_date_raw"])
    else:
        out.update(action="execution_summary",aggressor_side=_enum(AGGRESSORS,event["aggressor_side"]),
                   hidden_quantity=_quantity(event["hidden_quantity_raw"],optional=True),
                   cancel_quantity=_quantity(event["cancel_quantity_raw"],optional=True))
    return out
