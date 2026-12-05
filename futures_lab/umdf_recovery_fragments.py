"""Candidate recovery framing based on observed 10-byte headers."""
import struct

class RecoveryFragments:
    def __init__(self):
        self.pending = None
        self.dropped = 0

    def feed(self, data):
        """Yield complete (sequence, payload) records; never emit partial messages."""
        offset = 0
        while offset < len(data):
            if len(data)-offset < 10:
                self.pending = None
                raise ValueError("Truncated recovery header")
            seq, total, index, size = struct.unpack_from(">IHHH", data, offset)
            offset += 10
            if not 1 <= index <= total <= 4096 or not 0 < size <= len(data)-offset:
                self.pending = None
                raise ValueError("Invalid recovery record")
            payload = data[offset:offset+size]
            offset += size
            if index == 1:
                if self.pending is not None:
                    self.dropped += 1
                self.pending = None
                if total == 1:
                    yield seq, payload
                else:
                    self.pending = (seq,total,2,[payload])
            elif self.pending is None or self.pending[:3] != (seq,total,index):
                self.pending = None
                self.dropped += 1
            else:
                parts = self.pending[3]
                parts.append(payload)
                if index == total:
                    self.pending = None
                    yield seq, b"".join(parts)
                else:
                    self.pending = (seq,total,index+1,parts)
