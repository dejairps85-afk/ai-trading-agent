"""Versioned exploratory inputs; no target or absolute price level."""
from fractions import Fraction

FEATURES=("trade_delta_ratio","trade_coverage","spread_ticks","book_imbalance",
          "microprice_offset_ticks","liquidity_pressure","liquidity_activity")

def joint_inputs(joint):
    if joint.get("mode")!="PAPER_ONLY" or joint.get("training_approved") is not False:
        raise ValueError("Exploratory joint window required")
    window=joint["trade_window"]
    context=joint["liquidity_context"]
    liquidity=context["window"]
    metrics=window.features.liquidity
    if (window.security_id!=liquidity["security_id"] or
        window.start_ns!=context["start_ns"] or window.end_ns!=context["end_ns"] or
        metrics!=context["book_metrics"]):
        raise ValueError("Joint window mismatch")
    flow=window.features.flow
    total=flow.buy+flow.sell+flow.unknown
    if total<=0:
        raise ValueError("Missing trade volume")
    pressure=liquidity["relative_liquidity_pressure"]
    activity=sum(side["activity"] for side in liquidity["sides"].values())
    values=(Fraction(flow.delta,total),Fraction(flow.buy+flow.sell,total),
            metrics.spread_ticks,metrics.imbalance,
            metrics.microprice_ticks-Fraction(metrics.bid_ticks+metrics.ask_ticks,2),
            pressure,activity)
    return dict(schema="joint_v1",features=FEATURES,inputs=values,
                symbol=window.symbol,security_id=window.security_id,
                start_ns=window.start_ns,end_ns=window.end_ns,
                missing_features=tuple(name for name,value in zip(FEATURES,values) if value is None),
                training_approved=False,mode="PAPER_ONLY")
