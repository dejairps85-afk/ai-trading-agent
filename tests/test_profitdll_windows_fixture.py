"""Native ABI smoke test with a deliberately synthetic DLL, not ProfitDLL."""
import os
import sys
import unittest
from pathlib import Path
from futures_lab.ingestion_rules import file_sha256
from futures_lab.profitdll_windows_history import WindowsHistoryBackend
from futures_lab.profitdll_history_consumer import HistoricalRequest,paired_history
from futures_lab.profitdll_history_transport import HistoryTransport

FIXTURE=os.environ.get("QUANTUMFLOW_SYNTHETIC_DLL")
@unittest.skipUnless(sys.platform=="win32" and FIXTURE,"Synthetic Windows DLL fixture required")
class NativeFixtureTests(unittest.TestCase):
    def backend(self,**kwargs):
        p=Path(FIXTURE)
        args=dict(expected_sha256=file_sha256(p),abi_reviewed=True)
        args.update(kwargs)
        return WindowsHistoryBackend(p,**args)
    def collect(self,symbol):
        backend=self.backend()
        transport=HistoryTransport(backend,capacity=32)
        request=HistoricalRequest(symbol,"2026-12-11")
        r=transport.collect(request,activation="synthetic",user="synthetic",password="synthetic",connect_timeout=2,history_timeout=2)
        self.assertTrue(r["structurally_valid"],r)
        self.assertEqual(r["records"],4)
        self.assertFalse(r["order_permission"])
        self.assertEqual([e.side for e in request.events],["buy","unknown","sell","unknown"])
        return request
    def test_native_paired_callbacks(self):
        f=self.collect("INDZ26");m=self.collect("WINZ26")
        r=paired_history(f,m)
        self.assertEqual(r["groups"][0]["outcomes"],{"up":1})
        self.assertFalse(r["native_connection_verified"])
        self.assertFalse(r["live_approved"])
    def test_wrong_hash_rejected_before_load(self):
        with self.assertRaisesRegex(ValueError,"identity mismatch"):self.backend(expected_sha256="0"*64)
    def test_review_required(self):
        with self.assertRaisesRegex(ValueError,"Verify exact local SDK ABI"):self.backend(abi_reviewed=False)
if __name__=="__main__":unittest.main()
