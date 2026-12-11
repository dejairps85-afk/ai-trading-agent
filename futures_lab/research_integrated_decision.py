"""Research-only composition; caller must supply synchronized causal observations."""
from .research_market_regime import market_regime
from .research_adaptive_score import adaptive_score

def evaluate_window(book, flow, prices, *, tick_size, synchronized=False,
                    transient=None, bid_absorption=False, ask_absorption=False):
    if synchronized is not True or not book.valid or not flow.valid:
        return dict(decision='flat',reason='unsynchronized_or_invalid',score=0)
    quotes=book.best_quotes()
    if quotes is None:
        return dict(decision='flat',reason='missing_or_crossed_quotes',score=0)
    metrics=flow.metrics()
    if len(flow.events)<flow.events.maxlen:
        return dict(decision='flat',reason='flow_warmup',score=0)
    regime=market_regime(prices,tick_size=tick_size)
    result=adaptive_score(book_valid=book.valid,flow_valid=flow.valid,
        coverage=metrics['coverage'],delta=metrics['normalized_delta'],
        imbalance=book.imbalance(),regime=regime,transient=transient,
        bid_absorption=bid_absorption,ask_absorption=ask_absorption)
    return dict(result,regime=regime,spread=str(quotes[1]-quotes[0]),
                training_approved=False,live_approved=False)
