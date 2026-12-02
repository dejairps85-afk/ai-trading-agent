"""Quote-inferred flow features, separate from exchange-certified aggression."""
from fractions import Fraction
from .umdf_pretrade_alignment import align_pretrade

def pretrade_windows(events, *, security_id, max_age_ns, window_ns):
    if type(window_ns) is not int or window_ns <= 0:
        raise ValueError("Invalid window size")
    start = None
    rows = []
    for row in align_pretrade(events, security_id=security_id, max_age_ns=max_age_ns):
        bucket = row["timestamp_ns"] // window_ns * window_ns
        if start is not None and bucket != start:
            yield _summarize(start, window_ns, security_id, rows)
            rows = []
        start = bucket
        rows.append(row)
    # Final bucket is deliberately omitted: its completion is not established.

def _summarize(start, duration, sid, rows):
    total = sum(r["quantity"] for r in rows)
    buy = sum(r["quantity"] for r in rows if r["inferred_side"] == "buy")
    sell = sum(r["quantity"] for r in rows if r["inferred_side"] == "sell")
    n = len(rows)
    return dict(schema="quote_inferred_pretrade_v1", security_id=sid,
                start_ns=start, end_ns=start+duration,
                inputs=(Fraction(buy-sell,total), Fraction(buy+sell,total),
                        Fraction(sum(r["metrics"].spread_ticks for r in rows),n),
                        sum(r["metrics"].imbalance for r in rows)/n,
                        rows[-1]["ticks"]-rows[0]["ticks"], total),
                end_ticks=rows[-1]["ticks"], trades=n,
                aggressor_verified=False, training_approved=False)
