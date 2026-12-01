"""Daily bulletin features; never expose same-session closing data."""
from datetime import date
from decimal import Decimal
from bisect import bisect_left

def positive(row, key):
    try:
        v = Decimal(str(row[key]))
        return v if v.is_finite() and v > 0 else None
    except (KeyError, ValueError, ArithmeticError):
        return None

class DailyContext:
    def __init__(self, rows):
        self.rows = {}
        for row in rows:
            day = date.fromisoformat(row["date"])
            symbol = row["symbol"]
            by_day = self.rows.setdefault(symbol, {})
            if day in by_day and by_day[day] != row:
                raise ValueError("Conflicting daily context")
            by_day[day] = dict(row)
        self.days = {s: sorted(r) for s,r in self.rows.items()}

    def before(self, symbol, session):
        """Use only earlier dated reports; publication lag not certified."""
        day = date.fromisoformat(session)
        days = self.days.get(symbol, [])
        i = bisect_left(days, day)
        if not i:
            return None
        prior = days[i-1]
        row = self.rows[symbol][prior]
        close = positive(row, "close")
        high = positive(row, "high")
        low = positive(row, "low")
        prev = positive(row, "previous_settlement")
        settlement = positive(row, "settlement")
        result = {"source_date": prior.isoformat(),
                  "age_days": (day-prior).days,
                  "publication_verified": False}
        if close and high and low and high >= close >= low:
            result["range_ratio"] = float((high-low)/close)
        if prev and settlement:
            result["settlement_return"] = float(settlement/prev-1)
        for key in ("trade_count", "open_interest"):
            v = positive(row, key)
            if v is not None:
                result[key] = float(v)
        return result
