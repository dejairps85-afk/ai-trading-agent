"""Paper-only callback handoff scaffold; no native DLL bindings or routing."""
from queue import Queue, Full, Empty
from threading import Lock

class ProfitFeedBuffer:
    def __init__(self, capacity=4096):
        if type(capacity) is not int or not 1<=capacity<=100000:
            raise ValueError("Invalid capacity")
        self._queue=Queue(capacity)
        self._lock=Lock()
        self._ready=False
        self._overflow=False
        self._epoch=0

    def reset(self):
        """Consumer must rebuild all book state after receiving a new epoch."""
        with self._lock:
            self._ready=False
            self._overflow=False
            self._epoch+=1
            while True:
                try:
                    self._queue.get_nowait()
                except Empty:
                    break
            return self._epoch

    def connection(self, *, login, market, license_valid):
        with self._lock:
            ready=all(v is True for v in (login,market,license_valid))
            if not ready and self._ready:
                self._overflow=True
            self._ready=ready

    def publish(self, event):
        """Adapter must supply an immutable, copied and validated event."""
        with self._lock:
            if not self._ready or self._overflow:
                return False
            try:
                self._queue.put_nowait((self._epoch,event))
                return True
            except Full:
                self._overflow=True
                return False

    def drain(self, limit=256):
        if type(limit) is not int or not 1<=limit<=4096:
            raise ValueError("Invalid drain limit")
        with self._lock:
            if not self._ready or self._overflow:
                raise RuntimeError("Feed invalid; reset and rebuild required")
            items=[]
            for _ in range(limit):
                try:
                    items.append(self._queue.get_nowait())
                except Empty:
                    break
            return tuple(items)
