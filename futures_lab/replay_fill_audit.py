"""Offline audit of a synthetic replay fill ledger. No broker or order APIs."""
from dataclasses import dataclass
from decimal import Decimal
from datetime import date
import re

SPECS = {
    "WIN": (Decimal("5"), Decimal("0.20"), Decimal("1.00")),
    "WDO": (Decimal("0.5"), Decimal("10"), Decimal("2.40")),
}


@dataclass(frozen=True)
class SyntheticFill:
    fill_id: str
    sequence: int
    elapsed_ms: int
    side: str
    quantity: int
    price: Decimal


def audit_synthetic_fills(symbol, session_date, fills, *, synthetic):
    """Audit isolated, fully closed, single-position round trips.

    Sequence and elapsed milliseconds are explicit synthetic fixture fields,
    never derived from Profit Trade CSV row order. One fill per leg, no
    scaling, partial fills or reversals. This is not a fill model.
    """
    if synthetic is not True:
        raise ValueError("synthetic fixtures only")
    if not isinstance(symbol, str) or not re.fullmatch(r"(WIN|WDO)[FGHJKMNQUVXZ][0-9]{2}", symbol):
        raise ValueError("explicit mini contract required")
    if type(session_date) is not date:
        raise ValueError("explicit session date required")
    tick, point_value, fee = SPECS[symbol[:3]]
    seen = set()
    prior_ms = -1
    entry = None
    trips = []
    net = Decimal("0")
    peak = net
    drawdown = net
    for expected, fill in enumerate(fills, 1):
        if not isinstance(fill, SyntheticFill):
            raise ValueError("invalid fill")
        if not isinstance(fill.fill_id, str) or not fill.fill_id.strip() or fill.fill_id in seen:
            raise ValueError("missing or duplicate fill ID")
        if type(fill.sequence) is not int or fill.sequence != expected:
            raise ValueError("sequence gap or reorder")
        if type(fill.elapsed_ms) is not int or fill.elapsed_ms < 0 or fill.elapsed_ms < prior_ms:
            raise ValueError("invalid or regressing clock")
        if fill.side not in ("BUY", "SELL") or type(fill.quantity) is not int or fill.quantity <= 0:
            raise ValueError("invalid side or quantity")
        if not isinstance(fill.price, Decimal) or not fill.price.is_finite() or fill.price <= 0 or fill.price % tick:
            raise ValueError("invalid tick price")
        seen.add(fill.fill_id)
        prior_ms = fill.elapsed_ms
        if entry is None:
            entry = fill
            continue
        if entry.side == fill.side or entry.quantity != fill.quantity:
            raise ValueError("unsupported scaling, partial fill or reversal")
        sign = 1 if entry.side == "BUY" else -1
        gross = (fill.price - entry.price) * sign * point_value * fill.quantity
        cost = fee * fill.quantity
        result = gross - cost
        net += result
        peak = max(peak, net)
        drawdown = max(drawdown, peak - net)
        trips.append({"entry_id": entry.fill_id, "exit_id": fill.fill_id,
                      "quantity": fill.quantity, "duration_ms": fill.elapsed_ms - entry.elapsed_ms,
                      "gross_brl": gross, "cost_brl": cost, "net_brl": result})
        entry = None
    if entry is not None:
        raise ValueError("open position at end of fixture")
    return {"synthetic": True, "symbol": symbol, "session_date": session_date.isoformat(),
            "round_trips": trips, "net_brl": net, "realized_drawdown_brl": drawdown,
            "wins": sum(t["net_brl"] > 0 for t in trips),
            "losses": sum(t["net_brl"] < 0 for t in trips),
            "flat": sum(t["net_brl"] == 0 for t in trips)}
