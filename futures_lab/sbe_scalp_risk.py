"""Descriptive scalp risk statistics; never select or promote a model."""
from collections import Counter
from fractions import Fraction

def summarize(episodes):
    counts=Counter()
    previous_exit=None
    equity=peak=drawdown=0
    profit=loss=0
    completed=0
    max_loss_run=loss_run=0
    seen=set()
    target_triggers=target_realized=0
    for r in sorted(episodes,key=lambda r:r["signal_packet"]):
        p=r["signal_packet"]
        if type(p) is not int or p in seen or (previous_exit is not None and p<=previous_exit):
            raise ValueError("Repeated or overlapping episodes")
        seen.add(p)
        status=r["status"]
        counts[status]+=1
        if status!="completed":
            if status not in ("censored_entry","censored_exit","rejected_entry_spread"):
                raise ValueError("Unknown outcome")
            if "net_quote_brl" in r:
                raise ValueError("Unobserved result cannot have PnL")
            continue
        entry,trigger,exit=(r[k] for k in ("entry_packet","trigger_packet","exit_packet"))
        n=r["net_quote_brl"]
        if any(type(v) is not int for v in (entry,trigger,exit,n)) or not p<entry<=trigger<exit:
            raise ValueError("Invalid observed chronology")
        if r.get("training_approved") is not False or r.get("live_approved") is not False or r.get("executable_pnl") is not False:
            raise ValueError("Research-only rows required")
        previous_exit=exit
        completed+=1
        equity+=n
        peak=max(peak,equity)
        drawdown=max(drawdown,peak-equity)
        if n>0:profit+=n
        if n<0:loss-=n
        loss_run=loss_run+1 if n<0 else 0
        max_loss_run=max(max_loss_run,loss_run)
        target_triggers+=r["exit_reason"]=="target"
        target_realized+=r["target_realized"] is True
    wins=sum(r["status"]=="completed" and r["net_quote_brl"]>0 for r in episodes)
    censored=counts["censored_entry"]+counts["censored_exit"]
    return dict(completed=completed,status_counts=dict(counts),wins=wins,
                win_rate=str(Fraction(wins,completed)) if completed else None,
                net_quote_brl=equity,gross_positive_net_brl=profit,gross_negative_net_brl=loss,
                profit_factor=str(Fraction(profit,loss)) if loss else None,
                mean_net_brl=str(Fraction(equity,completed)) if completed else None,
                observed_max_drawdown_brl=drawdown,longest_loss_streak=max_loss_run,
                target_triggers=target_triggers,target_realized=target_realized,
                censored=censored,complete_outcomes_only=True,
                training_approved=False,live_approved=False,executable_pnl=False)
