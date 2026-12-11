"""Single-request Market Data transport, with injectable backend for offline tests.

Callbacks enqueue copied scalars only. No native calls in callbacks, no orders.
Caller must use a dedicated worker process; native calls may block.
"""
from queue import Queue,Empty,Full
from threading import Event
from time import monotonic
from .profitdll_history_consumer import HistoricalRequest

EXPECTED={0:0,2:4,3:0}

class HistoryTransport:
    def __init__(self,backend,*,capacity=65536):
        if type(capacity) is not int or capacity<1:raise ValueError("Invalid capacity")
        self.backend=backend;self.queue=Queue(capacity)
        self.overflow=Event();self.used=False
        self.states={};self.ready_seen=False
        self.closing=False
    def enqueue(self,kind,*values):
        try:self.queue.put_nowait((kind,values))
        except (Full,Exception):self.overflow.set()
    def _next(self,request,timeout):
        if self.overflow.is_set():raise ValueError("Callback overflow or copy failure")
        try:kind,v=self.queue.get(timeout=timeout)
        except Empty:return
        if kind=="state":
            typ,result=v
            if typ==1:
                if result in (2,5):raise ValueError("Unexpected routing connection")
                return
            if typ not in EXPECTED:raise ValueError("Unknown connection state")
            self.states[typ]=result
            if self.ready_seen and not self.closing and result!=EXPECTED[typ]:raise ValueError("Connection lost")
            if not self.closing and (typ==0 and result!=0 or typ==3 and result!=0):raise ValueError("Login or activation rejected")
            self.ready_seen=self.ready_seen or all(self.states.get(k)==n for k,n in EXPECTED.items())
        elif kind=="trade":
            sym,exchange,feed,stamp,num,price,qty,typ=v
            if feed!=0:raise ValueError("Unexpected feed")
            request.trade(symbol=sym,exchange=exchange,stamp=stamp,trade_number=num,price=price,quantity=qty,trade_type=typ)
        elif kind=="progress":
            sym,exchange,feed,progress=v
            if feed!=0:raise ValueError("Unexpected feed")
            request.update_progress(symbol=sym,exchange=exchange,progress=progress)
        else:raise ValueError("Callback copy failure")
    def _until(self,request,predicate,seconds):
        deadline=monotonic()+seconds
        while not predicate():
            left=deadline-monotonic()
            if left<=0:raise TimeoutError("Market Data callback timeout")
            self._next(request,min(left,.1))
        if self.overflow.is_set():raise ValueError("Callback overflow or copy failure")
    def collect(self,request,*,activation,user,password,connect_timeout=30,history_timeout=300):
        if self.used or type(request) is not HistoricalRequest:raise ValueError("Single request transport required")
        if any(not isinstance(s,str) or not s or "\x00" in s for s in (activation,user,password)):raise ValueError("Local credentials required")
        if any(type(v) not in (int,float) or not 0<v<=3600 for v in (connect_timeout,history_timeout)):raise ValueError("Invalid timeout")
        self.used=True;initialized=False
        try:
            # Backend installs all callback references before initialization.
            if self.backend.initialize(self.enqueue,activation,user,password)!=0:raise ValueError("Market initialization rejected")
            initialized=True
            self._until(request,lambda:self.ready_seen,connect_timeout)
            if self.backend.register_history()!=0:raise ValueError("History registration rejected")
            # The call can synchronously enqueue data. Consumer starts before draining.
            ret=self.backend.request(*request.parameters())
            if not request.start(login=True,market=True,license_valid=True,return_code=ret):raise ValueError("History request rejected")
            self._until(request,lambda:request.completed,history_timeout)
            while not self.queue.empty():self._next(request,0)
            # Finalize producer before accepting completion; expected shutdown
            # state changes are allowed, but any late trade/progress is rejected.
        except Exception as exc:
            request.invalidate(type(exc).__name__+": "+str(exc))
        finally:
            if initialized:
                self.closing=True
                try:
                    if self.backend.finalize()!=0:raise ValueError("Finalize rejected")
                    while not self.queue.empty():self._next(request,0)
                except Exception as exc:request.invalidate(type(exc).__name__+": "+str(exc))
            if self.overflow.is_set():request.invalidate("Callback overflow or copy failure")
        return request.report()
