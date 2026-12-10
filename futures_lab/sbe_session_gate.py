"""Conservative SBE session evidence checks; never grants training approval."""
import re
from datetime import date, datetime
from pathlib import PurePosixPath


def _day(value):
    if not isinstance(value, str):
        return None
    try:
        parsed = date.fromisoformat(value)
        return parsed.isoformat() if parsed.isoformat() == value else None
    except ValueError:
        return None


def screen_session(member, capture_dates, sending_dates, prior_dates=(),
                   verified_exchange_date=None, production_verified=False,
                   full_capture_verified=False, catalog_verified=False):
    """Clock agreement alone cannot prove the original exchange session."""
    match = re.match(r"^(\d{8})_", PurePosixPath(str(member)).name)
    try:
        filename_date = datetime.strptime(match.group(1), "%Y%m%d").date().isoformat() if match else None
    except ValueError:
        filename_date = None
    capture = tuple(capture_dates)
    sending = tuple(sending_dates)
    reasons = []
    if not filename_date:
        reasons.append("filename_date_missing")
    if len(capture) != 1 or not all(_day(d) for d in capture):
        reasons.append("capture_date_ambiguous")
    if len(sending) != 1 or not all(_day(d) for d in sending):
        reasons.append("sending_date_ambiguous")
    if capture != sending:
        reasons.append("clock_disagreement")
    if filename_date and (capture != (filename_date,) or sending != (filename_date,)):
        reasons.append("filename_clock_disagreement")
    exchange = _day(verified_exchange_date)
    if not exchange or capture != (exchange,) or sending != (exchange,) or filename_date != exchange:
        reasons.append("exchange_session_unverified_or_inconsistent")
    if exchange and exchange in prior_dates:
        reasons.append("reused_session")
    for name, flag in (("production_unverified", production_verified),
                       ("full_capture_unverified", full_capture_verified),
                       ("catalog_unverified", catalog_verified)):
        if flag is not True:
            reasons.append(name)
    return {"filename_date": filename_date, "capture_dates": capture,
            "sending_dates": sending, "verified_exchange_date": exchange,
            "eligible_for_independent_review": not reasons, "reasons": tuple(reasons),
            "mode": "PAPER_ONLY", "training_approved": False, "live_approved": False}
