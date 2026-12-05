"""Research-only heuristic; not a calibrated probability or execution signal."""
from fractions import Fraction

def adaptive_score(*, book_valid, flow_valid, coverage, delta, imbalance,
                   regime, transient, bid_absorption=False, ask_absorption=False):
    if not book_valid or not flow_valid or transient is not False:
        return dict(decision='flat',reason='integrity_or_liquidity',score=0)
    if regime not in ('uptrend','downtrend','range','mixed','volatile','insufficient'):
        raise ValueError('unknown regime')
    if regime in ('mixed','volatile','insufficient') or coverage is None or delta is None or imbalance is None:
        return dict(decision='flat',reason='insufficient_or_uncertain',score=0)
    coverage,delta,imbalance=map(Fraction,(coverage,delta,imbalance))
    if not 0<=coverage<=1 or not -1<=delta<=1 or not -1<=imbalance<=1:
        raise ValueError('invalid metrics')
    if coverage<Fraction(9,10) or (bid_absorption and ask_absorption):
        return dict(decision='flat',reason='coverage_or_conflict',score=0)
    score=2*(delta>=Fraction(1,5))-2*(delta<=-Fraction(1,5))
    score+=int(imbalance>=Fraction(1,5))-int(imbalance<=-Fraction(1,5))
    score+=2*int(bid_absorption)-2*int(ask_absorption)
    score+=int(regime=='uptrend')-int(regime=='downtrend')
    buy=score>=4 and regime!='downtrend' and (regime!='range' or bid_absorption)
    sell=score<=-4 and regime!='uptrend' and (regime!='range' or ask_absorption)
    return dict(decision='buy_candidate' if buy else 'sell_candidate' if sell else 'flat',reason='heuristic',score=score)
