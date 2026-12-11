"""Descriptive monitoring, not statistical proof of drift or automatic training."""
from decimal import Decimal

def monitor_learning(store, *, symbol, model, cutoff_ns, window, min_decline):
    if type(window) is not int or window<2:
        raise ValueError("Invalid window")
    if not isinstance(min_decline,Decimal) or not min_decline.is_finite() or min_decline<=0:
        raise ValueError("Invalid decline threshold")
    rows=[r for r in store.resolved_before(cutoff_ns)
          if r["symbol"]==symbol and r["model"]==model and r["direction"]!=0]
    rows.sort(key=lambda r:(r["observed_ns"],r["id"]))
    result=dict(symbol=symbol,model=model,count=len(rows),retrain_requested=False,
        mode="PAPER_ONLY",training_approved=False,live_approved=False)
    if len(rows)<2*window:
        return dict(result,status="insufficient_history")
    def stats(group):
        values=[r["net"] for r in group]
        return dict(mean=sum(values,Decimal(0))/len(values),
            wins=sum(v>0 for v in values),losses=sum(v<0 for v in values),
            net=sum(values,Decimal(0)))
    prior=stats(rows[-2*window:-window])
    recent=stats(rows[-window:])
    decline=prior["mean"]-recent["mean"]
    alert=decline>=min_decline or recent["net"]<0
    return dict(result,status="review_required" if alert else "no_alert",
        prior=prior,recent=recent,decline=decline,retrain_requested=alert)
