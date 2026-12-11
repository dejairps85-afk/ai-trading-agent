"""ProfitDLL historical callback consumer; no native DLL, login or routing.

Based on Nelogica's documented legacy THistoryTradeCallback. Call these
methods from a serialized consumer, not the native ConnectorThread.
One request per object. Completion is necessary, not proof of completeness.
"""
from collections import Counter
from datetime import datetime,date,time
from decimal import Decimal
from zoneinfo import ZoneInfo
import re
from .session_observer import TradeEvent
from .paired_aggression_study import PairedAggressionStudy
from .paired_aggression_csv import FROZEN_HOLDOUT

TRADE_TYPES={1:"unknown",2:"buy",3:"sell",4:"unknown",5:"unknown",6:"unknown",7:"unknown",8:"unknown",9:"unknown",10:"unknown",11:"unknown",12:"unknown",13:"unknown",32:"unknown"}
ZONE=ZoneInfo("America/Sao_Paulo")

class HistoricalRequest:
    def __init__(self,symbol,day,*,max_events=6000000):
        if not re.fullmatch(r"(WIN|WDO|IND|DOL)[FGHJKMNQUVXZ][0-9]{2}",symbol):raise ValueError("Explicit futures contract required")
        self.day=date.fromisoformat(day)
        if day in FROZEN_HOLDOUT:raise ValueError("Frozen holdout")
        if self.day.weekday()>=5:raise ValueError("Weekday request required")
        if type(max_events) is not int or max_events<1:raise ValueError("Invalid capacity")
        self.symbol=symbol;self.max_events=max_events
        self.tick=Decimal("5") if symbol.startswith(("IND","WIN")) else Decimal("0.5")
        self.events=[];self.ids=set();self.types=Counter();self.progress=0
        self.active=False;self.completed=False;self.failure=None;self.last=None

    def parameters(self):
        d=self.day.strftime("%d/%m/%Y")
        return (self.symbol,"F",d+" 09:15:00",d+" 16:30:00")

    def start(self,*,login,market,license_valid,return_code):
        if self.active or self.completed or self.failure:raise RuntimeError("Request cannot be reused")
        if not all(x is True for x in (login,market,license_valid)) or type(return_code) is not int or return_code!=0:
            self.failure="connection_or_request_rejected";return False
        self.active=True;return True

    def invalidate(self,reason="disconnect_or_overflow"):
        self.failure=str(reason);self.active=False;self.completed=False

    def _check(self,symbol,exchange):
        if self.failure or not self.active or self.completed:raise ValueError("Unexpected callback state")
        if symbol!=self.symbol or exchange!="F":raise ValueError("Unexpected callback asset")

    def trade(self,*,symbol,exchange,stamp,trade_number,price,quantity,trade_type):
        try:
            self._check(symbol,exchange)
            if type(trade_type) is not int or trade_type not in TRADE_TYPES:raise ValueError("Unrecognized trade type")
            if type(trade_number) is not int or not 0<=trade_number<=4294967295 or trade_number in self.ids:raise ValueError("Invalid or duplicate trade number")
            if type(quantity) is not int or quantity<=0:raise ValueError("Invalid quantity")
            if len(self.events)>=self.max_events:raise ValueError("History capacity exceeded")
            if not isinstance(stamp,str) or not re.fullmatch(r"[0-9]{2}/[0-9]{2}/[0-9]{4} [0-9]{2}:[0-9]{2}:[0-9]{2}\.[0-9]{3}",stamp):raise ValueError("Invalid timestamp layout")
            ts=datetime.strptime(stamp,"%d/%m/%Y %H:%M:%S.%f")
            a=ts.replace(tzinfo=ZONE,fold=0);b=ts.replace(tzinfo=ZONE,fold=1)
            if a.utcoffset()!=b.utcoffset():raise ValueError("Ambiguous local time")
            ts=a
            if ts.date()!=self.day or not time(9,15)<=ts.time()<=time(16,30):raise ValueError("Trade outside requested window")
            if self.last is not None and ts<self.last:raise ValueError("Time regression")
            if type(price) not in (float,int,Decimal):raise ValueError("Invalid price type")
            p=Decimal(str(price))
            if not p.is_finite() or p<=0 or p%self.tick:raise ValueError("Off-grid price")
            e=TradeEvent(symbol,str(trade_number),ts,int(p/self.tick),quantity,TRADE_TYPES[trade_type])
            self.events.append(e);self.ids.add(trade_number);self.types[trade_type]+=1;self.last=ts
        except (ValueError,ArithmeticError,TypeError) as exc:
            self.invalidate(exc);raise

    def update_progress(self,*,symbol,exchange,progress):
        try:
            self._check(symbol,exchange)
            if type(progress) is not int or not self.progress<=progress<=100:raise ValueError("Invalid progress")
            self.progress=progress
            if progress==100:
                self.active=False;self.completed=True
        except (ValueError,TypeError) as exc:
            self.invalidate(exc);raise

    def report(self):
        valid=self.completed and not self.failure and bool(self.events)
        return dict(symbol=self.symbol,session_date=self.day.isoformat(),progress=self.progress,records=len(self.events),trade_type_counts=dict(self.types),structurally_valid=valid,failure=self.failure if self.failure else None if valid else "incomplete_or_empty",source_provenance_verified=False,side_source_verified=False,source_completeness_verified=False,live_approved=False,training_approved=False,order_permission=False)

def paired_history(full,mini,*,max_events=6000000):
    if type(full) is not HistoricalRequest or type(mini) is not HistoricalRequest:raise ValueError("Historical requests required")
    if full.day!=mini.day or not full.report()["structurally_valid"] or not mini.report()["structurally_valid"]:raise ValueError("Both requests must complete successfully on same date")
    study=PairedAggressionStudy(full_symbol=full.symbol,mini_symbol=mini.symbol,session_date=full.day.isoformat(),max_events=max_events)
    for source in (full,mini):
        for e in source.events:study.add(e)
    return dict(study.finish(),historical_requests=[full.report(),mini.report()],native_connection_verified=False,source_kind="documented_profitdll_callback_consumer")
