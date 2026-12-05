"""Synthetic synchronized snapshots only; not a certified B3 adapter."""
from collections import deque
from .research_order_book import ResearchBook
from .research_aggression_flow import AggressionFlow
from .research_integrated_decision import evaluate_window
from .research_paper_replay import replay

def signal_events(windows, *, flow_window=20):
    book=ResearchBook()
    flow=AggressionFlow(flow_window)
    prices=deque(maxlen=20)
    last=None
    for seq,orders,side,quantity,trade_price,transient in windows:
        if type(seq) is not int or (last is not None and seq!=last+1):
            raise ValueError('noncontiguous synthetic window')
        last=seq
        if type(trade_price) is not int or trade_price<=0:
            raise ValueError('invalid tick price')
        book.reset(seq,orders)
        flow.append(seq,side,quantity)
        prices.append(trade_price)
        quotes=book.best_quotes()
        if quotes is None or any(p!=int(p) for p in quotes):
            raise ValueError('invalid synthetic tick quotes')
        result=evaluate_window(book,flow,prices,tick_size=1,
            synchronized=True,transient=transient)
        yield seq,int(quotes[0]),int(quotes[1]),result['decision'],True

def replay_snapshots(windows, *, flow_window=20, **risk_config):
    return replay(signal_events(windows,flow_window=flow_window),**risk_config)
