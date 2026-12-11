"""Read-only session observer for normalized market-data callbacks.

No DLL bindings, broker access, order messages or automatic model updates.
One observer per contract/session. Any disconnect, overflow or invalid
event invalidates the whole report; do not bridge reconnection gaps.
"""
from dataclasses import dataclass
from datetime import date,datetime
from threading import Lock
from zoneinfo import ZoneInfo
import re
from .profit_feed_buffer import ProfitFeedBuffer
from .trade_response_windows import TradeResponseStudy

@dataclass(frozen=True)
class TradeEvent:
    symbol:str
    trade_id:str
    stamp:datetime
    price_ticks:int
    quantity:int
    side:str

class SessionObserver:
    def __init__(self, *, symbol, session_date, capacity=4096, max_trades=5000000, response_settings=None):
        if not re.fullmatch(r"(WIN|WDO)[FGHJKMNQUVXZ][0-9]{2}",symbol):raise ValueError("Explicit mini contract required")
        if type(max_trades) is not int or max_trades<1:raise ValueError("Invalid trade limit")
        self.symbol=symbol
        self.day=date.fromisoformat(session_date)
        self.zone=ZoneInfo("America/Sao_Paulo")
        self.max_trades=max_trades
        self._buffer=ProfitFeedBuffer(capacity)
        self._study=TradeResponseStudy(**(response_settings or {}))
        self._lock=Lock()
        self._seen=set()
        self._active=False
        self._closed=False
        self._failure=None
        self._processed=0

    def connection(self, *, login, market, license_valid):
        with self._lock:
            if self._closed or self._failure:return False
            ready=all(v is True for v in (login,market,license_valid))
            if self._active and not ready:self._failure="connection_lost"
            self._buffer.connection(login=login,market=market,license_valid=license_valid)
            self._active=ready and self._failure is None
            return self._active

    def publish(self,event):
        with self._lock:
            if not self._active or self._closed or self._failure:return False
            if type(event) is not TradeEvent:
                self._failure="invalid_event_type"
                return False
            if not self._buffer.publish(event):
                self._failure="buffer_overflow_or_invalid"
                return False
            return True

    def _drain(self,limit):
        if not self._active or self._failure:return 0
        try:
            batch=self._buffer.drain(limit)
            for _,event in batch:
                if event.symbol!=self.symbol or type(event.trade_id) is not str or not event.trade_id.strip() or event.trade_id in self._seen:
                    raise ValueError("Contract or trade identity mismatch")
                if not isinstance(event.stamp,datetime) or event.stamp.utcoffset() is None:
                    raise ValueError("Missing timezone")
                stamp=event.stamp.astimezone(self.zone)
                if stamp.date()!=self.day:raise ValueError("Session mismatch")
                if len(self._seen)>=self.max_trades:raise ValueError("Trade capacity exceeded")
                self._study.add(stamp,event.price_ticks,event.quantity,event.side)
                self._seen.add(event.trade_id)
                self._processed+=1
            return len(batch)
        except (RuntimeError,ValueError,TypeError,OverflowError) as exc:
            self._failure=str(exc)
            return 0

    def drain(self,limit=256):
        if type(limit) is not int or not 1<=limit<=4096:raise ValueError("Invalid drain limit")
        with self._lock:
            if self._closed:return 0
            return self._drain(limit)

    def finish(self):
        """Close explicitly; caller must stop the source before calling."""
        with self._lock:
            if self._closed:raise RuntimeError("Observer already closed")
            if self._active and not self._failure:
                while self._drain(4096):pass
            self._closed=True
            valid=self._active and self._failure is None and self._processed>0
            return dict(symbol=self.symbol,session_date=self.day.isoformat(),processed_trades=self._processed,
                        structurally_valid=valid,failure=self._failure if self._failure else None if valid else "no_valid_active_data",
                        study=self._study.finish() if valid else None,source_completeness_verified=False,
                        source_provenance_verified=False,independent_sessions_verified=False,
                        order_permission=False,training_approved=False,live_approved=False,mode="OBSERVE_ONLY")
