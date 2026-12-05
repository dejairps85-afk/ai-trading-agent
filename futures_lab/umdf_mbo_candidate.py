"""Candidate MBO mapping; explicit wire semantics required from caller."""
from .umdf_order_book import Order, DeleteOrder
from .fast_decimal import price_ticks

def normalize_offer(fields, *, tick_size, side_codes, action_codes,
                    identity_field="OrderID"):
    side = side_codes.get(fields.get("MDEntryType"))
    if side not in ("buy", "sell"):
        raise ValueError("Unsupported offer side")
    action = action_codes.get(fields.get("MDUpdateAction"))
    if action not in ("add", "change", "delete"):
        raise ValueError("Unsupported offer action")
    identity = fields[identity_field]
    from .umdf_order_book import OrderBook
    if not OrderBook._valid_id(identity):
        raise ValueError("Invalid offer identity")
    if action == "delete":
        return action, DeleteOrder(identity, side)
    quantity = fields["MDEntrySize"]
    if type(quantity) is not int or quantity <= 0:
        raise ValueError("Invalid offer quantity")
    ticks = price_ticks(fields["MDEntryPx"], tick_size)
    order = Order(identity, side, ticks, quantity)
    OrderBook._validate(order)
    return action, order
