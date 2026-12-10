"""Exploratory absorption hypothesis on completed packet windows.

Replenishment is gross displayed additions at an anchored price; it does not
establish participant identity, execution attribution or iceberg orders.
"""
from fractions import Fraction


def assess_window(*, buy, sell, unknown, trade_quantity, start_mid_twice,
                  end_mid_twice, min_mid_twice, max_mid_twice,
                  bid_added, ask_added, bid_initial, ask_initial,
                  bid_final, ask_final, valid, min_delta=50,
                  max_move_ticks=2, min_replenishment=25):
    quantities=(buy,sell,unknown,trade_quantity,bid_added,ask_added,
                bid_initial,ask_initial,bid_final,ask_final)
    prices=(start_mid_twice,end_mid_twice,min_mid_twice,max_mid_twice)
    if any(type(x) is not int or x<0 for x in quantities) or any(type(x) is not int or x<=0 for x in prices):
        raise ValueError("Invalid window measurements")
    if not min_mid_twice<=min(start_mid_twice,end_mid_twice)<=max(start_mid_twice,end_mid_twice)<=max_mid_twice:
        raise ValueError("Invalid price range")
    if any(type(x) is not int or x<=0 for x in (min_delta,min_replenishment)) or type(max_move_ticks) is not int or max_move_ticks<0:
        raise ValueError("Invalid thresholds")
    total=buy+sell+unknown
    delta=buy-sell
    matched=total==trade_quantity and total>0
    label="none"
    if valid is not True or not matched or unknown:
        label="insufficient_evidence"
    elif delta<=-min_delta and start_mid_twice-min_mid_twice<=2*max_move_ticks and bid_added>=min_replenishment and bid_final>=bid_initial:
        label="possible_buy_absorption"
    elif delta>=min_delta and max_mid_twice-start_mid_twice<=2*max_move_ticks and ask_added>=min_replenishment and ask_final>=ask_initial:
        label="possible_sell_absorption"
    return {"hypothesis":label,"delta":delta,"summary_quantity":total,
            "trade_quantity":trade_quantity,"aggregate_volume_matches":matched,
            "mid_displacement_ticks":str(Fraction(end_mid_twice-start_mid_twice,2)),
            "down_excursion_ticks":str(Fraction(start_mid_twice-min_mid_twice,2)),
            "up_excursion_ticks":str(Fraction(max_mid_twice-start_mid_twice,2)),
            "bid_added":bid_added,"ask_added":ask_added,
            "bid_initial":bid_initial,"ask_initial":ask_initial,
            "bid_final":bid_final,"ask_final":ask_final,
            "execution_attribution_verified":False,"volume_deduplicated":False,
            "training_approved":False,"live_approved":False,"mode":"PAPER_ONLY"}
