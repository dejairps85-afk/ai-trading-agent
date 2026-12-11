"""Research-only absorption hypothesis over a validated event window."""
from decimal import Decimal

def absorption_candidate(*, book_valid, side, executed, replenished,
                         start_price, end_price, tick_size,
                         min_executed=100, min_replenishment=Decimal('0.5')):
    if not book_valid:
        return False
    if side not in ('bid','ask'):
        raise ValueError('invalid side')
    if any(type(x) is not int or x < 0 for x in (executed,replenished)) or min_executed <= 0:
        raise ValueError('invalid volume')
    start,end,tick,ratio=map(lambda x: Decimal(str(x)),
                             (start_price,end_price,tick_size,min_replenishment))
    if not all(x.is_finite() for x in (start,end,tick,ratio)) or min(start,end,tick)<=0 or not 0<ratio<=1:
        raise ValueError('invalid parameters')
    adverse = start-end if side=='bid' else end-start
    return (executed >= min_executed and
            Decimal(replenished) >= Decimal(executed)*ratio and
            adverse <= tick)
