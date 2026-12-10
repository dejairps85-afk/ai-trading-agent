"""Decode B3 LocalMktDate and compare original transaction dates without approving training."""
from datetime import date, timedelta, datetime, timezone
from zoneinfo import ZoneInfo

EPOCH = date(1970, 1, 1)
SAO_PAULO = ZoneInfo("America/Sao_Paulo")


def decode_local_market_date(raw):
    """B3 LocalMktDate: uint16 days since 1970-01-01; reserve null sentinel."""
    if type(raw) is not int or not 0 <= raw < 65535:
        raise ValueError("Invalid LocalMktDate")
    return (EPOCH + timedelta(days=raw)).isoformat()


def decode_transaction_day(ns):
    if type(ns) is not int or not 0 <= ns < 2**64-1:
        raise ValueError("Invalid transaction timestamp")
    seconds = ns // 1_000_000_000
    return datetime.fromtimestamp(seconds, timezone.utc).astimezone(SAO_PAULO).date().isoformat()


def summarize_trade_dates(raw_counts):
    """Keep Trade_53 separate from ExecutionStatistics_56; counts are messages."""
    decoded, rejected = {}, {}
    for key, count in raw_counts.items():
        try:
            template, raw = key.split(":")
            if template not in ("53", "56") or type(count) is not int or count <= 0:
                raise ValueError("Invalid message count or template")
            day = decode_local_market_date(int(raw))
            target = decoded.setdefault(template, {})
            target[day] = target.get(day, 0) + count
        except (ValueError, AttributeError):
            rejected[str(key)] = count
    return {"decoded_message_counts": decoded, "rejected": rejected,
            "exchange_session_verified": False, "training_approved": False,
            "live_approved": False, "mode": "PAPER_ONLY"}
