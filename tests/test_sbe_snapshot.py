import struct
import unittest
from decimal import Decimal
from futures_lab.sbe_snapshot import header, orders, SnapshotOrders
from futures_lab.sbe_fixed_events import SCHEMA_SHA256


class SnapshotTests(unittest.TestCase):
    def head(self,bids=1,offers=1):
        return header(struct.pack("<QIIIIH2xIH",123,31,17,bids,offers,2,1,10124))

    def group(self):
        entries=[]
        for oid,side,price in ((10,48,1267450000),(11,49,1267500000)):
            b=bytearray(42)
            struct.pack_into("<qq",b,0,price,7)
            struct.pack_into("<Q",b,32,oid)
            b[40]=side
            entries.append(b)
        # Synthetic dimension layout; production widths must come from XML.
        return struct.pack("<QHB",123,42,2)+b"".join(entries)

    def decode(self,body):
        return orders(body,dimension_size=3,block_offset=0,block_width=2,
                      count_offset=2,count_width=1,tick_size=Decimal("5"),
                      schema_sha256=SCHEMA_SHA256)

    def test_header_and_group(self):
        h=self.head()
        self.assertEqual((h.packet_sequence,h.report_sequence,h.sequence_version),(31,1,10124))
        sid,entries=self.decode(self.group())
        self.assertEqual([(e.side,e.ticks,e.quantity) for e in entries],
                         [("buy",25349,7),("sell",25350,7)])
        collector=SnapshotOrders(h)
        collector.append(sid,entries)
        self.assertEqual(collector.finish(),entries)

    def test_incomplete_duplicate_and_wrong_id(self):
        sid,entries=self.decode(self.group())
        for kind in ("duplicate","wrong","incomplete"):
            c=SnapshotOrders(self.head())
            with self.subTest(kind=kind),self.assertRaises(ValueError):
                if kind=="duplicate":
                    c.append(sid,(entries[0],entries[0]))
                elif kind=="wrong":
                    c.append(124,entries)
                else:
                    c.append(sid,entries[:1])
                    c.finish()

    def test_invalid_group_size(self):
        for data in (self.group()[:-1],self.group()+b"0"):
            with self.assertRaises(ValueError):
                self.decode(data)
