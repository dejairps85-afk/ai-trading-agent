import struct
import unittest
from futures_lab.umdf_recovery_fragments import RecoveryFragments

def record(seq,total,index,payload):
    return struct.pack(">IHHH",seq,total,index,len(payload))+payload

class RecoveryTest(unittest.TestCase):
    def test_packed(self):
        a=RecoveryFragments()
        self.assertEqual(list(a.feed(record(1,1,1,b"a")+record(2,1,1,b"b"))),[(1,b"a"),(2,b"b")])
    def test_fragments(self):
        a=RecoveryFragments()
        self.assertEqual(list(a.feed(record(1,2,1,b"a"))),[])
        self.assertEqual(list(a.feed(record(1,2,2,b"b")+record(2,1,1,b"c"))),[(1,b"ab"),(2,b"c")])
    def test_missing(self):
        a=RecoveryFragments()
        list(a.feed(record(1,3,1,b"a")))
        self.assertEqual(list(a.feed(record(1,3,3,b"c"))),[])
        self.assertEqual(a.dropped,1)
    def test_truncated(self):
        with self.assertRaises(ValueError):
            list(RecoveryFragments().feed(record(1,1,1,b"abc")[:-1]))
