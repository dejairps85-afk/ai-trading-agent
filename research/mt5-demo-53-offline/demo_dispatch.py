"""Clear Demo order dispatch for a single autonomous pilot attempt.

No process starts when imported. Caller must supply a fresh, persisted inference,
a configured exact demo binding, an explicitly authorized session date
(``authorized_session``, America/Sao_Paulo) and an independently verified
session clock. There is no default or hardcoded session: a missing, invalid,
weekend or non-matching authorized date blocks dispatch (fail-closed).
An uncertain attempt is not retried, even with a new signal or after a restart.
Position lifecycle/recovery belongs to the integrating process.
"""
from dataclasses import dataclass
from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo
from decimal import Decimal, ROUND_FLOOR
from math import isfinite
from pathlib import PureWindowsPath
from contextlib import closing
from sqlite3 import connect
from typing import NamedTuple

from gate import Context, reject

MINI = "WDOF27"
FULL = "DOLF27"
SERVER = "ClearInvestimentos-DEMO"
CLOCK_SHIFT = 10800
SESSION_TZ = ZoneInfo("America/Sao_Paulo")
MAGIC = 26121755
# Conservative reservation includes stop distance, spread, estimated fees and
# extra price movement. It is not a guarantee against gaps or slippage.
RISK_CENT = 6500

# MT5 TRADE_RETCODE_* values that mean the request was refused and no order or
# position exists. Anything else (10008 placed, 10009 done, 10010 partial,
# 10011 error, 10012 timeout, 10031 no connection, unknown codes) may have
# reached the market and must be reconciled against positions/orders/history.
REJECTED_RETCODES = frozenset(
    {10004, 10006, 10007, 10013, 10014, 10015, 10016, 10017, 10018, 10019,
     10020, 10021, 10022, 10024, 10026, 10027, 10028, 10029, 10030, 10032,
     10033, 10034, 10035, 10036, 10038, 10039, 10040, 10041, 10042, 10043,
     10044, 10045, 10046})
DONE_RETCODE = 10009


class Result(NamedTuple):
    status: str
    retcode: int | None = None
    order: int | None = None
    deal: int | None = None


@dataclass(frozen=True)
class Inputs:
    signal: object
    mini_input_utc: float
    full_input_utc: float
    clock_verified: bool
    # End of the model's target window (UTC epoch). When set, the integrating
    # process closes the position at this time; None keeps the legacy
    # behaviour of waiting for the broker-side stop/target only.
    exit_deadline_utc: float | None = None


class Blocked(Exception):
    pass


def parse_authorized_session(value):
    """Return the authorized session date, or None when not authorizable.

    Accepts a ``datetime.date`` (not ``datetime``) or a strict ISO
    ``YYYY-MM-DD`` string. Missing/invalid values and weekend dates return
    None so dispatch stays blocked instead of guessing a session.
    """
    if type(value) is date:
        parsed = value
    elif type(value) is str:
        try:
            parsed = date.fromisoformat(value)
        except ValueError:
            return None
        if parsed.isoformat() != value:
            return None
    else:
        return None
    if parsed.weekday() >= 5:  # Saturday/Sunday: no B3 session to authorize.
        return None
    return parsed


class Dispatcher:
    def __init__(self, api, login, ledger, clock, *, terminal_path,
                 authorized_session=None, armed=False):
        if type(login) is not int or login <= 0 or str(ledger) in ("", ":memory:"):
            raise ValueError("exact demo login and persistent ledger required")
        self.api, self.login, self.ledger, self.clock = api, login, ledger, clock
        self.authorized_session = parse_authorized_session(authorized_session)
        self.terminal_path = PureWindowsPath(terminal_path)
        if not self.terminal_path.is_absolute():
            raise ValueError("dedicated terminal path required")
        self.armed = armed is True

    def _account(self):
        a, t = self.api.account_info(), self.api.terminal_info()
        if not a or not t or not t.connected:
            raise Blocked("disconnected")
        if (a.server.casefold() != SERVER.casefold() or a.trade_mode != 0
                or a.login != self.login or a.currency != "BRL"
                or PureWindowsPath(t.path) != self.terminal_path):
            raise Blocked("not_verified_demo")
        if not (a.trade_allowed and a.trade_expert and t.trade_allowed) or t.tradeapi_disabled:
            raise Blocked("trade_disabled")

    def _ready(self, inputs):
        self._account()
        p, o = self.api.positions_get(), self.api.orders_get()
        if p is None or o is None:
            raise Blocked("state_unknown")
        if p or o:
            raise Blocked("not_flat")
        now = self.clock()
        if not isfinite(now):
            raise Blocked("bad_clock")
        local = datetime.fromtimestamp(now, SESSION_TZ)
        if (self.authorized_session is None
                or local.date() != self.authorized_session
                or local.weekday() >= 5
                or not 9 * 60 + 15 <= local.hour * 60 + local.minute < 13 * 60 + 55):
            raise Blocked("outside_authorized_session")
        if inputs.clock_verified is not True:
            raise Blocked("unverified_clock")
        for s, stamp in ((MINI, inputs.mini_input_utc), (FULL, inputs.full_input_utc)):
            if not isfinite(stamp) or not 0 <= now - stamp <= 2:
                raise Blocked("stale_input_" + s)
        q = self.api.symbol_info_tick(MINI)
        if not q or not all(isfinite(n) and n > 0 for n in (q.bid, q.ask)):
            raise Blocked("invalid_quote")
        if not 0 <= q.ask - q.bid <= 1 or any(round(n * 2) != n * 2 for n in (q.bid, q.ask)):
            raise Blocked("invalid_spread_or_grid")
        m = self.api.symbol_info(MINI)
        if (not m or not m.visible or m.trade_mode != 4 or m.trade_tick_size != .5
                or m.trade_stops_level * m.point > 4 or not m.filling_mode & 1
                or m.order_mode & 49 != 49
                or not m.volume_min <= 1 <= m.volume_max or m.volume_step != 1):
            raise Blocked("broker_protection_or_contract_unverified")
        start = local.replace(hour=0, minute=0, second=0, microsecond=0).astimezone(timezone.utc)
        deals = self.api.history_deals_get(start, datetime.fromtimestamp(now, timezone.utc))
        if deals is None:
            raise Blocked("daily_history_unavailable")
        # Never count cash credits as strategy profit. Reserve extra costs on each
        # closed deal for the admission gate only; this is not a P&L report.
        daily = Decimal(0)
        for d in deals:
            if d.type in (0, 1):
                for n in (d.profit, d.commission, d.swap, d.fee):
                    if not isfinite(n):
                        raise Blocked("invalid_daily_history")
                    daily += Decimal(str(n))
                if d.entry != 0:
                    daily -= Decimal("2.40")
        daily_cents = int((daily * 100).to_integral_value(rounding=ROUND_FLOOR))
        reason = reject(Context(True, True, True, now, q.time_msc / 1000 + CLOCK_SHIFT,
                                0, 0, daily_cents, RISK_CENT, True, True), inputs.signal)
        if reason:
            raise Blocked(reason)
        return q

    def submit(self, inputs):
        if not self.armed:
            return Result("disabled")
        try:
            q = self._ready(inputs)
            buy = inputs.signal.side == 1
            request = dict(action=self.api.TRADE_ACTION_DEAL, symbol=MINI, volume=1.0,
                           type=self.api.ORDER_TYPE_BUY if buy else self.api.ORDER_TYPE_SELL,
                           price=q.ask if buy else q.bid, sl=q.bid-4 if buy else q.ask+4,
                           tp=q.ask+4 if buy else q.bid-4, deviation=0,
                           type_filling=self.api.ORDER_FILLING_FOK,
                           type_time=self.api.ORDER_TIME_DAY, magic=MAGIC, comment="qf_demo_53")
            chk = self.api.order_check(request)
            if chk is None or chk.retcode != 0:
                return Result("order_check_rejected", getattr(chk, "retcode", None))
            with closing(connect(self.ledger)) as db:
                with db:
                    db.execute("PRAGMA synchronous=FULL")
                    db.execute("CREATE TABLE IF NOT EXISTS demo_pilot (slot INTEGER PRIMARY KEY CHECK(slot=1), signal_key TEXT NOT NULL, state TEXT NOT NULL)")
                    cur = db.execute("INSERT OR IGNORE INTO demo_pilot VALUES (1, ?, 'reserved')",
                                     (inputs.signal.key,))
                    if not cur.rowcount:
                        return Result("already_reserved")
            try:
                fresh = self._ready(inputs)
                if (fresh.bid, fresh.ask) != (q.bid, q.ask):
                    raise Blocked("quote_changed_after_check")
                self._account()
                now = self.clock()
                if not all(isfinite(t) and 0 <= now-t <= 2 for t in
                           (fresh.time_msc/1000+CLOCK_SHIFT, inputs.mini_input_utc,
                            inputs.full_input_utc, inputs.signal.persisted_utc)
                           ) or not now < inputs.signal.deadline_utc:
                    raise Blocked("expired_before_send")
            except Blocked:
                # In this branch the code has not called the broker's send.
                with closing(connect(self.ledger)) as db:
                    with db:
                        db.execute("DELETE FROM demo_pilot WHERE slot=1 AND state='reserved'")
                raise
            reply = self.api.order_send(request)
            if reply is None:
                return Result("send_unknown_do_not_retry")
            with closing(connect(self.ledger)) as db:
                with db:
                    db.execute("UPDATE demo_pilot SET state=? WHERE slot=1", (str(reply.retcode),))
            return Result("broker_reply_reconcile", reply.retcode, reply.order, reply.deal)
        except Blocked as exc:
            return Result(str(exc))

    def close_position(self, position):
        """Close one of this pilot's own positions at market (demo only).

        Only a position carrying this pilot's magic number, symbol and size is
        ever touched; foreign positions are refused. Requires the dispatcher
        to be armed and the same demo-account checks as entry. The caller
        confirms the exit afterwards from position and deal history.
        """
        if not self.armed:
            return Result("disabled")
        try:
            self._account()
        except Blocked as exc:
            return Result(str(exc))
        ticket = getattr(position, "ticket", None)
        if (getattr(position, "magic", None) != MAGIC
                or getattr(position, "symbol", None) != MINI
                or float(getattr(position, "volume", 0)) != 1.0
                or type(ticket) is not int or ticket <= 0
                or getattr(position, "type", None) not in (0, 1)
                or not getattr(position, "identifier", None)):
            return Result("not_our_position")
        q = self.api.symbol_info_tick(MINI)
        if not q or not all(isfinite(n) and n > 0 for n in (q.bid, q.ask)):
            return Result("invalid_quote")
        is_long = getattr(position, "type", 0) == getattr(
            self.api, "POSITION_TYPE_BUY", 0)
        request = dict(action=self.api.TRADE_ACTION_DEAL, symbol=MINI,
                       volume=1.0, position=ticket,
                       type=self.api.ORDER_TYPE_SELL if is_long else self.api.ORDER_TYPE_BUY,
                       price=q.bid if is_long else q.ask, deviation=0,
                       type_filling=self.api.ORDER_FILLING_FOK,
                       type_time=self.api.ORDER_TIME_DAY, magic=MAGIC,
                       comment="qf_demo_exit")
        chk = self.api.order_check(request)
        if chk is None or chk.retcode != 0:
            return Result("close_check_rejected", getattr(chk, "retcode", None))
        identity = ("ticket", "identifier", "symbol", "magic", "volume", "type")
        current = self.api.positions_get()
        orders = self.api.orders_get()
        if (not current or len(current) != 1 or orders is None or orders
                or any(getattr(current[0], k, None) != getattr(position, k)
                       for k in identity)):
            return Result("close_state_changed")
        quote = self.api.symbol_info_tick(MINI)
        if not quote or (quote.bid, quote.ask) != (q.bid, q.ask):
            return Result("close_quote_changed")
        try:
            self._account()
        except Blocked as exc:
            return Result(str(exc))
        reply = self.api.order_send(request)
        if reply is None:
            return Result("close_send_unknown")
        return Result("broker_reply_reconcile", reply.retcode, reply.order, reply.deal)
