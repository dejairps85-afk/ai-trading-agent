"""Realized closed-trade metrics; excludes unrealized intratrade drawdown."""
from fractions import Fraction

def paper_metrics(net_results, *, initial_equity_cents):
    if type(initial_equity_cents) is not int or initial_equity_cents<=0:
        raise ValueError('invalid initial equity')
    equity=peak=initial_equity_cents
    drawdown=0
    relative_drawdown=Fraction(0)
    wins=losses=flat=gross_profit=gross_loss=0
    for pnl in net_results:
        if type(pnl) is not int:
            raise ValueError('expected integer net cents')
        if pnl>0:
            wins+=1
            gross_profit+=pnl
        elif pnl<0:
            losses+=1
            gross_loss-=pnl
        else:
            flat+=1
        equity+=pnl
        peak=max(peak,equity)
        drawdown=max(drawdown,peak-equity)
        relative_drawdown=max(relative_drawdown,Fraction(peak-equity,peak))
    n=wins+losses+flat
    return dict(trades=n,wins=wins,losses=losses,flat=flat,
        net_cents=equity-initial_equity_cents,ending_equity_cents=equity,
        win_rate=Fraction(wins,n) if n else None,
        profit_factor=Fraction(gross_profit,gross_loss) if gross_loss else None,
        expectancy_cents=Fraction(equity-initial_equity_cents,n) if n else None,
        payoff_ratio=Fraction(gross_profit*losses,gross_loss*wins) if wins and losses else None,
        max_realized_drawdown_cents=drawdown,max_realized_drawdown_fraction=relative_drawdown,
        live_approved=False)
