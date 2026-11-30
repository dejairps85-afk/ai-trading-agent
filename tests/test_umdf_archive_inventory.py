import tempfile
import unittest
import struct
from pathlib import Path
from zipfile import ZipFile
from futures_lab.umdf_archive_inventory import inspect_archive

class ArchiveInventoryTests(unittest.TestCase):
    def test_valid_header(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"capture.zip"
            with ZipFile(p,"w") as z:
                z.writestr("capture.pcap",struct.pack("<IHHIIII",0xa1b2c3d4,2,4,0,0,65535,1))
            r=inspect_archive(p)
            self.assertEqual(r["status"],"pcap_found")
            self.assertEqual(r["members"][0]["link_type"],1)
            self.assertFalse(r["full_crc_verified"])
            self.assertFalse(r["training_approved"])

    def test_invalid_zip(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"bad.zip"
            p.write_bytes(b"not a zip")
            self.assertEqual(inspect_archive(p)["status"],"unreadable")

    def test_invalid_header(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"bad.zip"
            with ZipFile(p,"w") as z:
                z.writestr("bad.pcap",b"invalid")
            self.assertEqual(inspect_archive(p)["status"],"no_valid_pcap_header")
