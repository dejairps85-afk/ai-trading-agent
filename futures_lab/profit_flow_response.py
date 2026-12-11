"""Synthetic fixed-second price-response research; no fill or order model."""
from collections import defaultdict
from datetime import date, datetime, timedelta
from decimal import Decimal
from .profit_trade_parquet import SIDES
from .replay_fill_audit import SPECS
from .profit_flow_pair import _symbol_pair


def measure_synthetic_flow_response(flow, mini_trades, *, synthetic,
                                    horizons=(5, 10, 30, 60)):
    """Compare mini candidates and the subset confirmed by the full contract.

    Use quantity-weighted prices of Buyer/Seller-labelled synthetic trades
    in [decision, decision+1s) and [decision+h, decision+h+1s).
    No interpolation, nearest trade, intrasecond ordering, or fill inference.
    Missing endpoints remain missing. Every candidate appears in coverage
    denominators. Overlapping windows are descriptive, not independent tests.
    """
    if synthetic is not True or flow.get("synthetic") is not True or any(
            flow.get(k) is not False for k in
            ("training_approved", "live_approved", "order_permission")):
        raise ValueError("synthetic unapproved flow only")
    horizons = tuple(horizons)
    if (not horizons or any(type(h) is not int or h not in (5,10,30,60) for h in horizons)
            or tuple(sorted(set(horizons))) != horizons):
        raise ValueError("unique increasing approved horizons required")
    symbol, day = flow["mini_symbol"], flow["session_date"]
    _symbol_pair(flow["full_symbol"], symbol)
    width, latency = flow["seconds"], flow["latency_seconds"]
    if type(day) is not date or type(width) is not int or width not in (1,5,10,30):
        raise ValueError("invalid session or width")
    if type(latency) is not int or latency < 1:
        raise ValueError("positive assumed latency required")
    tick = SPECS[symbol[:3]][0]
    # Sum exact price*quantity and quantity; no reliance on source row order.
    seconds = defaultdict(lambda: [Decimal(0), 0])
    for trade in mini_trades:
        t, p, q, label = (trade[k] for k in
                         ("timestamp_local","price","quantity","label"))
        if (trade["symbol"] != symbol or trade["session_date"] != day
                or not isinstance(t, datetime) or t.tzinfo is not None
                or t.date() != day or t.microsecond
                or not isinstance(p, Decimal) or not p.is_finite()
                or p <= 0 or p % tick or type(q) is not int or q <= 0
                or label not in SIDES):
            raise ValueError("invalid synthetic trade")
        if label in ("Buyer","Seller"):
            bucket = seconds[t]
            bucket[0] += p*q
            bucket[1] += q

    def vwap(t):
        values = seconds.get(t)
        return values[0]/values[1] if values else None

    previous = None
    rows = []
    for row in flow["rows"]:
        start, close, decision = (row[k] for k in
             ("start_local","bucket_closed_local","decision_not_before_local"))
        if (not isinstance(start, datetime) or start.tzinfo is not None
                or start.microsecond or start.date() != day
                or (start.hour*3600+start.minute*60+start.second) % width
                or (previous is not None and start <= previous)
                or close != start+timedelta(seconds=width)
                or decision != close+timedelta(seconds=latency)):
            raise ValueError("inconsistent flow clock")
        previous = start
        direction, confirmed = row["mini_only_direction"], row["full_confirmed_direction"]
        if (type(direction) is not int or direction not in (-1,0,1)
                or type(confirmed) is not int or confirmed not in (0,direction)):
            raise ValueError("confirmation must be a subset with identical direction")
        if not direction:
            continue
        reference = vwap(decision)
        responses = {}
        for h in horizons:
            end = vwap(decision+timedelta(seconds=h))
            signed = ((end-reference)*direction/tick
                      if reference is not None and end is not None else None)
            responses[h] = {"future_vwap":end,"signed_move_ticks":signed}
        rows.append({"decision_local":decision,"direction":direction,
                     "confirmed":bool(confirmed),"reference_vwap":reference,
                     "responses":responses})

    def describe(group, h):
        observed = [r["responses"][h]["signed_move_ticks"] for r in group]
        valid = [v for v in observed if v is not None]
        n = len(group)
        return {"candidates":n,"observed":len(valid),"missing":n-len(valid),
                "coverage":Decimal(len(valid))/n if n else None,
                "mean_signed_ticks":sum(valid,Decimal(0))/len(valid) if valid else None,
                "positive_fraction":Decimal(sum(v>0 for v in valid))/len(valid) if valid else None}

    yes = [r for r in rows if r["confirmed"]]
    no = [r for r in rows if not r["confirmed"]]
    summary = {h:{"mini_only":describe(rows,h),"full_confirmed":describe(yes,h),
                  "not_confirmed":describe(no,h)} for h in horizons}
    return {"synthetic":True,"symbol":symbol,"session_date":day,
            "horizons":horizons,"rows":rows,"summary":summary,
            "primary_horizon_seconds":10 if 10 in horizons else None,
            "independence_verified":False,"complete_session_verified":False,
            "execution_pnl_available":False,"training_approved":False,
            "promotion_approved":False,"order_permission":False}
