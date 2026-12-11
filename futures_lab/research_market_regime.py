"""Research-only regime classification using completed observations."""
from decimal import Decimal

def market_regime(prices, *, tick_size, min_events=20, volatile_ticks=4):
    tick=Decimal(str(tick_size))
    threshold=Decimal(str(volatile_ticks))
    if not tick.is_finite() or tick<=0 or not threshold.is_finite() or threshold<=0 or type(min_events) is not int or min_events<2:
        raise ValueError('invalid configuration')
    p=[Decimal(str(x)) for x in prices]
    if any(not x.is_finite() or x<=0 for x in p):
        raise ValueError('invalid price')
    if len(p)<min_events:
        return 'insufficient'
    p=p[-min_events:]
    path=sum(abs(b-a) for a,b in zip(p,p[1:]))
    net=p[-1]-p[0]
    if path/((len(p)-1)*tick)>=threshold:
        return 'volatile'
    if path==0 or abs(net)/path<Decimal('0.3'):
        return 'range'
    if abs(net)/path>=Decimal('0.7'):
        return 'uptrend' if net>0 else 'downtrend'
    return 'mixed'
