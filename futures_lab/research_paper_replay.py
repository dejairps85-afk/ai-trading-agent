"""Synthetic single-session replay; candidate signals supplied externally."""
from decimal import Decimal
from .research_risk_gate import risk_gate
from .research_paper_execution import PaperPosition
from .research_paper_metrics import paper_metrics

def replay(events, *, initial_equity_cents, tick_value_cents, cost_cents,
           stop_ticks, gain_ticks, breakeven_trigger, trailing_trigger,
           trailing_offset, daily_loss_limit_cents, risk_fraction='0.005',
           max_contracts=1, slippage_ticks=1):
    if type(initial_equity_cents) is not int or initial_equity_cents<=0:
        raise ValueError('invalid initial equity')
    if type(slippage_ticks) is not int or slippage_ticks<0:
        raise ValueError('invalid slippage')
    position=None
    pending=None
    history=[]
    pnl=0
    last=None
    for event in events:
        seq,bid,ask,decision,valid=event
        if type(seq) is not int or (last is not None and seq!=last+1):
            raise ValueError('noncontiguous replay')
        last=seq
        if valid is not True or type(bid) is not int or type(ask) is not int or not 0<bid<ask:
            raise ValueError('invalid replay quote')
        if position is not None:
            result=position.observe(bid,ask)
            if result is not None:
                pnl+=result['net_cents']
                history.append(dict(result,entry_sequence=entry_seq,exit_sequence=seq))
                position=None
            continue
        if pending is not None and initial_equity_cents+pnl>0:
            sizing=risk_gate(decision=pending,equity=initial_equity_cents+pnl,
                session_pnl=pnl,stop_ticks=stop_ticks+slippage_ticks,
                tick_value=tick_value_cents,round_trip_cost=cost_cents,
                risk_fraction=risk_fraction,daily_loss_limit=daily_loss_limit_cents,
                max_contracts=max_contracts,data_valid=True)
            if sizing['contracts']:
                position=PaperPosition(side='buy' if pending=='buy_candidate' else 'sell',
                    bid=bid,ask=ask,quantity=sizing['contracts'],stop_ticks=stop_ticks,
                    gain_ticks=gain_ticks,breakeven_trigger=breakeven_trigger,
                    trailing_trigger=trailing_trigger,trailing_offset=trailing_offset,
                    tick_value_cents=tick_value_cents,cost_cents=cost_cents,
                    slippage_ticks=slippage_ticks)
                entry_seq=seq
            pending=None
            if position is not None:
                continue
        pending=decision if decision in ('buy_candidate','sell_candidate') else None
    return dict(history=history,metrics=paper_metrics([x['net_cents'] for x in history],
                initial_equity_cents=initial_equity_cents),
                open_position=position is not None,unfilled_signal=pending is not None,
                training_approved=False,live_approved=False)
