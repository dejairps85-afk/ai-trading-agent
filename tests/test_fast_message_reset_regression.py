"""B3 UMDF 2.2.2 sections 3.1.9 and 3.1.15: reset every message."""
import unittest
from xml.etree.ElementTree import fromstring
from futures_lab.fast_message import compile_message


class FastResetRegression(unittest.TestCase):
    def test_delta_does_not_leak_across_messages(self):
        decode = compile_message(fromstring(
            '<template id="1"><int64 name="Qty"><delta/></int64></template>'
        ))
        payload = bytes.fromhex("c0 81 8a")
        self.assertEqual(decode(payload)["Qty"], 10)
        self.assertEqual(decode(payload)["Qty"], 10)
        self.assertEqual(decode(bytes.fromhex("c0 81 94"))["Qty"], 20)
        self.assertEqual(decode(payload)["Qty"], 10)

    def test_copy_does_not_leak_across_messages(self):
        decode = compile_message(fromstring(
            '<template id="1"><uInt32 name="Qty"><copy value="1"/></uInt32></template>'
        ))
        self.assertEqual(decode(bytes.fromhex("e0 81 8a"))["Qty"], 10)
        self.assertEqual(decode(bytes.fromhex("c0 81"))["Qty"], 1)


if __name__ == "__main__":
    unittest.main()
