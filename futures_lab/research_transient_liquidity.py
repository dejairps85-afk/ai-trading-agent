"""Research-only transient liquidity flag; does not infer trader intent."""
from fractions import Fraction

def transient_liquidity(*, book_valid, added, cancelled, executed, lifetime_ms,
                        min_size=100, max_lifetime_ms=500):
    if not book_valid:
        return None
    values=(added,cancelled,executed,lifetime_ms,min_size,max_lifetime_ms)
    if any(type(v) is not int or v<0 for v in values) or min_size==0 or max_lifetime_ms==0 or added==0:
        raise ValueError('invalid observations')
    if cancelled+executed>added:
        raise ValueError('inconsistent order lifecycle')
    return (added>=min_size and lifetime_ms<=max_lifetime_ms
            and Fraction(cancelled,added)>=Fraction(9,10)
            and Fraction(executed,added)<=Fraction(1,10))
