"""Strict offline snapshot decoding for audited B3 SBE schema 2 revision 17.

Header and MBO entry offsets from the pinned official XML in run 48456608469.
Group dimensions must be supplied from the same XML; no default wire guess.
A decoded snapshot is not a verified production session or training permission.
"""
from dataclasses import dataclass
from decimal import Decimal
import struct
from .sbe_fixed_events import SCHEMA_SHA256
from .sbe_normalize import signed64, SIDES
from .umdf_order_book import Order


@dataclass(frozen=True)
class SnapshotHeader:
    security_id: int
    packet_sequence: int
    total_reports: int
    bids: int
    offers: int
    stats: int
    report_sequence: int
    sequence_version: int


def header(body):
    if len(body)!=34:
        raise ValueError("Unexpected snapshot header length")
    sid,seq,reports,bids,offers,stats=struct.unpack_from("<QIIIIH",body)
    rpt,version=struct.unpack_from("<IH",body,28)
    if sid==0 or reports==0 or bids+offers>100000:
        raise ValueError("Invalid snapshot header")
    return SnapshotHeader(sid,seq,reports,bids,offers,stats,rpt,version)


def orders(body, *, dimension_size, block_offset, block_width, count_offset,
           count_width, tick_size, schema_sha256):
    if schema_sha256!=SCHEMA_SHA256:
        raise ValueError("Unverified schema")
    if not isinstance(tick_size,Decimal) or not tick_size.is_finite() or tick_size<=0:
        raise ValueError("Invalid tick size")
    if type(dimension_size) is not int or not 1<=dimension_size<=16:
        raise ValueError("Invalid dimension size")
    for off,width in ((block_offset,block_width),(count_offset,count_width)):
        if type(off) is not int or type(width) is not int or off<0 or width not in (1,2,4) or off+width>dimension_size:
            raise ValueError("Invalid dimension field")
    if set(range(block_offset,block_offset+block_width)) & set(range(count_offset,count_offset+count_width)):
        raise ValueError("Overlapping dimensions")
    if len(body)<8+dimension_size:
        raise ValueError("Short snapshot group")
    sid=int.from_bytes(body[:8],"little")
    dims=body[8:8+dimension_size]
    block=int.from_bytes(dims[block_offset:block_offset+block_width],"little")
    count=int.from_bytes(dims[count_offset:count_offset+count_width],"little")
    if sid==0 or block!=42 or count>100000 or len(body)!=8+dimension_size+block*count:
        raise ValueError("Unexpected snapshot group framing")
    out=[]
    for index in range(count):
        entry=body[8+dimension_size+index*block:8+dimension_size+(index+1)*block]
        price=signed64(int.from_bytes(entry[:8],"little"),optional=True)
        qty=signed64(int.from_bytes(entry[8:16],"little"))
        order_id=int.from_bytes(entry[32:40],"little")
        side=SIDES.get(entry[40])
        if price is None or qty<=0 or order_id in (0,(1<<64)-1) or side is None:
            raise ValueError("Unsupported snapshot order")
        pn,pd=Decimal(price).scaleb(-4).as_integer_ratio()
        tn,td=tick_size.as_integer_ratio()
        ticks,remainder=divmod(pn*td,pd*tn)
        if ticks<=0 or remainder:
            raise ValueError("Snapshot price outside tick grid")
        out.append(Order(order_id,side,ticks,qty))
    return sid,tuple(out)


class SnapshotOrders:
    """Collect orders within one header boundary; never assume stream continuity."""
    def __init__(self, snapshot_header):
        self.header=snapshot_header
        self.entries={}
        self.bids=self.offers=0

    def append(self, sid, entries):
        if sid!=self.header.security_id:
            raise ValueError("Snapshot instrument mismatch")
        for entry in entries:
            if entry.order_id in self.entries:
                raise ValueError("Duplicate snapshot order")
            if entry.side=="buy":
                self.bids+=1
            elif entry.side=="sell":
                self.offers+=1
            else:
                raise ValueError("Invalid side")
            if self.bids>self.header.bids or self.offers>self.header.offers:
                raise ValueError("Snapshot order count exceeded")
            self.entries[entry.order_id]=entry

    def finish(self):
        if (self.bids,self.offers)!=(self.header.bids,self.header.offers):
            raise ValueError("Incomplete snapshot order counts")
        return tuple(self.entries.values())
