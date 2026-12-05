import hashlib
import tempfile
import unittest
import zipfile
from pathlib import Path
from scripts.recover_b3_capture import recover

class RecoveryTests(unittest.TestCase):
    def test_complete(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            payload = b'\xd4\xc3\xb2\xa1' + b'abc' * 100000
            source = root / 'source.zip'
            with zipfile.ZipFile(source, 'w', compression=zipfile.ZIP_DEFLATED) as z:
                z.writestr('capture.pcap', payload)
            dest = root / 'capture.pcap'
            report = recover(source, dest)
            self.assertEqual(dest.read_bytes(), payload)
            self.assertEqual(report['sha256'], hashlib.sha256(payload).hexdigest())
            self.assertTrue(report['deflate_complete'])
            self.assertFalse(report['training_approved'])
            with self.assertRaises(FileExistsError):
                recover(source, dest)

    def test_truncated(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / 'source.zip'
            payload = hashlib.shake_256(b'test').digest(300000)
            with zipfile.ZipFile(source, 'w', compression=zipfile.ZIP_DEFLATED) as z:
                z.writestr('capture.pcap', payload)
            source.write_bytes(source.read_bytes()[:150000])
            dest = root / 'capture.pcap'
            report = recover(source, dest)
            self.assertFalse(report['deflate_complete'])
            self.assertGreater(report['recovered_bytes'], 0)
            self.assertTrue(payload.startswith(dest.read_bytes()))
            self.assertFalse(report['live_approved'])
