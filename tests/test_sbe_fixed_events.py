import struct
import unittest
from futures_lab.sbe_fixed_events import decode_fixed_message, FIELDS, SCHEMA_SHA256


def fixture(template, values=None, *, revision=17, trim=0):
    fields = FIELDS.get(template, {})
    body = bytearray(max((o+n for o,n in fields.values()), default=0))
    for name, value in dict(security_id=123, **(values or {})).items():
        if name in fields:
            o,n=fields[name]
            body[o:o+n]=value.to_bytes(n,"little")
    if trim:
        body=body[:-trim]
    return struct.pack("<6H",12+len(body),0xeb50,len(body),template,2,revision)+body


class SBEFixedEventsTests(unittest.TestCase):
    def decode(self, data):
        return decode_fixed_message(data, schema_sha256=SCHEMA_SHA256)

    def test_order_update(self):
        result=self.decode(fixture(50, {"order_id":999,"price_raw":123456,"quantity_raw":7,"update_action":1,"entry_type":48,"report_sequence":22}))
        for key,value in {"order_id":999,"price_raw":123456,"quantity_raw":7,"update_action":1,"entry_type":48,"report_sequence":22}.items():
            self.assertEqual(result[key],value)
        self.assertFalse(result["semantics_verified"])
        self.assertFalse(result["training_approved"])

    def test_delete_trade_and_summary(self):
        for template,fields in [(51,{"order_id":8}),(53,{"trade_id":12,"trade_date_raw":20740}),(55,{"aggressor_side":2})]:
            with self.subTest(template=template):
                result=self.decode(fixture(template,fields))
                for key,value in fields.items():
                    self.assertEqual(result[key],value)
                self.assertFalse(result["live_approved"])

    def test_reject_invalid_schema_and_block(self):
        data=fixture(50)
        with self.assertRaises(ValueError):
            decode_fixed_message(data,schema_sha256="bad")
        for bad in (data[:-1], fixture(50,revision=16),fixture(50,trim=1),b""):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.decode(bad)

    def test_unhandled_template(self):
        self.assertIsNone(self.decode(fixture(56)))
