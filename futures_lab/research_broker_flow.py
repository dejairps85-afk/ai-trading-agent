"""Exploratory flow for one validated contract and session, in arrival order."""
from collections import defaultdict
from fractions import Fraction

def broker_flow(trades):
    agents=defaultdict(lambda:[0,0])
    buy=sell=unknown=run=peak_buy=peak_sell=0
    last=None
    for stamp,quantity,side,agent in trades:
        if type(stamp) is not int or stamp<0 or (last is not None and stamp<last):
            raise ValueError("Invalid chronological order")
        if type(quantity) is not int or quantity<=0:
            raise ValueError("Invalid quantity")
        if side not in ("BUY","SELL","UNKNOWN","RLP"):
            raise ValueError("Invalid aggression")
        if agent is not None and (not isinstance(agent,str) or not agent.strip()):
            raise ValueError("Invalid broker identifier")
        last=stamp
        if side=="BUY":
            buy+=quantity
            run=max(0,run)+1
            peak_buy=max(peak_buy,run)
            if agent is not None:
                agents[agent][0]+=quantity
        elif side=="SELL":
            sell+=quantity
            run=min(0,run)-1
            peak_sell=max(peak_sell,-run)
            if agent is not None:
                agents[agent][1]+=quantity
        else:
            unknown+=quantity
            run=0
    total=buy+sell+unknown
    if not total:
        raise ValueError("Empty flow")
    known_agent=sum(sum(v) for v in agents.values())
    return dict(buy=buy,sell=sell,unknown=unknown,delta=buy-sell,
        aggression_coverage=Fraction(buy+sell,total),
        broker_coverage=Fraction(known_agent,total),
        longest_buy_run=peak_buy,longest_sell_run=peak_sell,current_run=run,
        brokers=tuple(dict(agent=k,buy=v[0],sell=v[1],delta=v[0]-v[1],
            share=Fraction(sum(v),known_agent)) for k,v in sorted(agents.items())),
        mode="PAPER_ONLY",training_approved=False,live_approved=False)
