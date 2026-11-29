"""Normalized book continuity guard; no wire mapping or provenance approval."""
from .umdf_order_book import OrderBook
from uuid import uuid4

class SequencedBook:
    def __init__(self, security_id, max_orders=100000):
        if type(security_id) is not int or security_id<=0:
            raise ValueError("Invalid instrument")
        self.security_id=security_id
        self.book=OrderBook(max_orders)
        self.last_sequence=None
        self.snapshot_id=None

    @staticmethod
    def _sequence(sequence):
        if type(sequence) is not int or not 0<=sequence<2**32:
            raise ValueError("Invalid sequence")

    def initialize(self, security_id, sequence, orders):
        self.book.valid=False
        self.last_sequence=None
        if type(security_id) is not int or security_id!=self.security_id:
            raise ValueError("Wrong instrument")
        self._sequence(sequence)
        self.book.initialize(orders)
        self.last_sequence=sequence
        self.snapshot_id=uuid4().hex

    def apply(self, security_id, sequence, updates):
        try:
            if not self.book.valid:
                raise RuntimeError("Snapshot required")
            if type(security_id) is not int or security_id!=self.security_id:
                raise ValueError("Wrong instrument")
            self._sequence(sequence)
            if sequence!=(self.last_sequence+1)%2**32:
                raise ValueError("Sequence discontinuity")
            report=self.book.apply(updates)
            self.last_sequence=sequence
            return dict(report,security_id=self.security_id,sequence=sequence,snapshot_id=self.snapshot_id,wire_sequence_verified=False)
        except Exception:
            self.book.valid=False
            raise

    def levels(self, side):
        return self.book.levels(side)

    def metrics(self, *, depth=5):
        from .umdf_book_metrics import measure_book
        return measure_book(self, depth=depth)
