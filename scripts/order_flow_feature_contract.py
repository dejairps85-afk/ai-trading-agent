"""Feature contract for verified trade and quote events, independent of model."""
import math

def features(events, *, aggressor_verified, book_verified):
    if aggressor_verified is not True or book_verified is not True:
        raise ValueError("Verified aggressor and reconstructed book required")
    rows = tuple(events)
    if len(rows)<2:
        raise ValueError("Insufficient events")
    symbol = rows[0]["symbol"]
    previous = None
    buy = sell = 0.0
    imbalance = []
    spreads = []
    prices = []
    for row in rows:
        if row["symbol"] != symbol:
            raise ValueError("Mixed contracts")
        seq = row["event_index"]
        if type(seq) is not int or (previous is not None and seq <= previous):
            raise ValueError("Nonincreasing event order")
        previous = seq
        price,qty,bid,ask,bq,aq = (row[k] for k in ("price","quantity","bid","ask","bid_quantity","ask_quantity"))
        if not all(math.isfinite(x) and x>0 for x in (price,qty,bid,ask,bq,aq)) or bid>=ask:
            raise ValueError("Invalid trade or book")
        side = row["aggressor"]
        if side=="buy":
            buy += qty
        elif side=="sell":
            sell += qty
        else:
            raise ValueError("Unknown aggressor")
        prices.append(price)
        imbalance.append((bq-aq)/(bq+aq))
        spreads.append(ask-bid)
    total=buy+sell
    return {"buy_volume":buy,"sell_volume":sell,"delta":buy-sell,
            "normalized_delta":(buy-sell)/total,
            "mean_book_imbalance":sum(imbalance)/len(rows),
            "last_book_imbalance":imbalance[-1],
            "mean_spread":sum(spreads)/len(rows),
            "price_change":prices[-1]-prices[0],
            "price_range":max(prices)-min(prices)}
