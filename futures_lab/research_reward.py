"""Reward for a single hypothetical round trip; no market execution."""
from decimal import Decimal

def trade_reward(*, action, move_ticks, tick_value, quantity, round_trip_cost,
                 adverse_ticks, risk_penalty):
    if type(action) is not int or action not in (-1,0,1):
        raise ValueError("Invalid action")
    if any(type(v) is not int for v in (move_ticks,quantity,adverse_ticks)) or quantity<=0 or adverse_ticks<0:
        raise ValueError("Invalid trade quantities")
    for v in (tick_value,round_trip_cost,risk_penalty):
        if not isinstance(v,Decimal) or not v.is_finite() or v<0:
            raise ValueError("Invalid monetary policy")
    if tick_value<=0:
        raise ValueError("Invalid tick value")
    gross=Decimal(action*move_ticks*quantity)*tick_value
    cost=round_trip_cost*quantity if action else Decimal(0)
    penalty=risk_penalty*adverse_ticks*quantity*tick_value if action else Decimal(0)
    return dict(gross=gross,cost=cost,net=gross-cost,penalty=penalty,
        reward=gross-cost-penalty,mode="PAPER_ONLY",live_approved=False)
