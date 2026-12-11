import unittest
from futures_lab.fast_cursor import Cursor
from futures_lab.fast_xml_registry import load_decoders

class RecoveryLimitTest(unittest.TestCase):
    def test_limit(self):
        xml=b'<templates><template id="1" name="T"><sequence name="S"><length name="N"/><uInt32 name="V"/></sequence></template></templates>'
        decode=load_decoders(xml,[1])[1]
        payload=bytes([0xc0,0x81,0x83,0x81,0x82,0x83])
        self.assertEqual(len(decode(payload,max_sequence_entries=3)["S"]),3)
        with self.assertRaisesRegex(ValueError,"Sequence too large"):
            decode(payload,max_sequence_entries=2)
    def test_invalid_limit(self):
        for limit in (0,250001,True):
            with self.assertRaises(ValueError):
                Cursor(b"",max_sequence_entries=limit)
