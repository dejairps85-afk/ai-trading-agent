"""Independent byte-offset fixtures for the official SBE revision 17 layout.

Unlike fixture builders derived from FIELDS, these wire samples explicitly
encode audited positions from run 48446040864. They test extraction, not
exchange semantics or production provenance.
"""
import struct
import unittest
from futures_lab.sbe_fixed_events import decode_fixed_message, SCHEMA_SHA256


def message(template, body):
    return struct.pack("<6H", 12+len(body), 0xeb50, len(body), template, 2, 17)+body


class IndependentWireFixtures(unittest.TestCase):
    def decode(self, template, body):
        return decode_fixed_message(message(template,body),schema_sha256=SCHEMA_SHA256)

    def test_order_update_distinct_wire_offsets(self):
        body=bytearray(72)
        struct.pack_into("<Q",body,0,100000194025)
        body[8:11]=bytes([128,1,48])
        struct.pack_into("<QQ",body,12,123456789,19)
        struct.pack_into("<QQIQ",body,36,123456789000,987654321,53,123456789111)
        struct.pack_into("<Q",body,64,7)
        event=self.decode(50,body)
        expected={"security_id":100000194025,"match_event":128,"update_action":1,
                  "entry_type":48,"price_raw":123456789,"quantity_raw":19,
                  "insert_time_ns":123456789000,"order_id":987654321,
                  "report_sequence":53,"transaction_time_ns":123456789111,
                  "previous_quantity_raw":7}
        for field,value in expected.items():
            self.assertEqual(event[field],value,field)

    def test_deletion_distinct_wire_offsets(self):
        body=bytearray(52)
        struct.pack_into("<Q",body,0,200001274202)
        body[8]=64
        body[10]=49
        struct.pack_into("<QQQI",body,16,17,123456789,1792009903801723030,212)
        struct.pack_into("<Q",body,44,123450000)
        event=self.decode(51,body)
        for field,value in {"security_id":200001274202,"entry_type":49,
                            "quantity_raw":17,"order_id":123456789,
                            "transaction_time_ns":1792009903801723030,
                            "report_sequence":212,"price_raw":123450000}.items():
            self.assertEqual(event[field],value,field)

    def test_trade_distinct_wire_offsets(self):
        body=bytearray(56)
        struct.pack_into("<Q",body,0,100000194025)
        body[8:10]=bytes([64,3])
        struct.pack_into("<HQQI",body,10,23,129999000,8,654321)
        struct.pack_into("<H",body,40,20740)
        struct.pack_into("<QI",body,44,1792009903801723030,331)
        event=self.decode(53,body)
        for field,value in {"trade_condition":23,"price_raw":129999000,"quantity_raw":8,
                            "trade_id":654321,"trade_date_raw":20740,
                            "transaction_time_ns":1792009903801723030,
                            "report_sequence":331}.items():
            self.assertEqual(event[field],value,field)

    def test_execution_summary_distinct_wire_offsets(self):
        body=bytearray(64)
        struct.pack_into("<Q",body,0,100000194025)
        body[10]=2
        struct.pack_into("<QQQQQI Q".replace(" ",""),body,12,135000000,12,4,3,
                         1792009903801723030,444,1792009903801723040)
        event=self.decode(55,body)
        for field,value in {"aggressor_side":2,"price_raw":135000000,"quantity_raw":12,
                            "hidden_quantity_raw":4,"cancel_quantity_raw":3,
                            "aggressor_time_ns":1792009903801723030,"report_sequence":444,
                            "transaction_time_ns":1792009903801723040}.items():
            self.assertEqual(event[field],value,field)
        self.assertFalse(event["semantics_verified"])
        self.assertFalse(event["training_approved"])
