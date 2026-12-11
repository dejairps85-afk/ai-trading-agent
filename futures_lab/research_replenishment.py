"""Synthetic same-price replenishment evidence, not iceberg identification."""
from decimal import Decimal

def replenishment_candidate(cycles, *, book_valid, min_cycles=3, min_executed=100):
    if not book_valid:
        return False
    if type(min_cycles) is not int or min_cycles < 2 or type(min_executed) is not int or min_executed < 1:
        raise ValueError('invalid thresholds')
    count = total = 0
    level = None
    for side, price, executed, added in cycles:
        price = Decimal(str(price))
        if side not in ('bid','ask') or not price.is_finite() or price <= 0:
            raise ValueError('invalid level')
        if any(type(q) is not int or q < 0 for q in (executed,added)):
            raise ValueError('invalid quantity')
        if level is None:
            level = (side,price)
        if (side,price) != level or executed == 0 or added * 2 < executed:
            return False
        count += 1
        total += executed
    return count >= min_cycles and total >= min_executed
