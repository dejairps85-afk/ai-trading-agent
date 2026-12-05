"""Paper research sizing only; no order execution."""
from decimal import Decimal, ROUND_FLOOR

def risk_gate(*, decision, equity, session_pnl, stop_ticks, tick_value,
              round_trip_cost, risk_fraction, daily_loss_limit,
              max_contracts, open_contracts=0, data_valid=False):
    def blocked(reason):
        return dict(contracts=0,reason=reason,live_approved=False)
    if data_valid is not True or decision not in ('buy_candidate','sell_candidate'):
        return blocked('invalid_or_flat')
    equity,pnl,tick,cost,fraction,limit=map(lambda x:Decimal(str(x)),
        (equity,session_pnl,tick_value,round_trip_cost,risk_fraction,daily_loss_limit))
    if not all(x.is_finite() for x in (equity,pnl,tick,cost,fraction,limit)):
        raise ValueError('nonfinite risk inputs')
    if equity<=0 or tick<=0 or cost<0 or not 0<fraction<=Decimal('0.01') or limit<=0:
        raise ValueError('invalid risk inputs')
    if any(type(x) is not int for x in (stop_ticks,max_contracts,open_contracts)) or stop_ticks<=0 or max_contracts<=0 or open_contracts<0:
        raise ValueError('invalid exposure')
    if open_contracts:
        return blocked('existing_exposure')
    remaining=limit+min(pnl,Decimal(0))
    if remaining<=0:
        return blocked('daily_loss_limit')
    per_contract=stop_ticks*tick+cost
    budget=min(equity*fraction,remaining)
    qty=min(max_contracts,int((budget/per_contract).to_integral_value(rounding=ROUND_FLOOR)))
    return dict(contracts=qty,reason='paper_candidate' if qty else 'insufficient_budget',
                estimated_stop_risk=str(qty*per_contract),live_approved=False)
