import unittest
from scripts.b3_mbp_audit_gate import candidates

class CaptureGateTest(unittest.TestCase):
    def test_gate(self):
        valid = dict(member="sample.pcap", status="pcap audited", regressions=0, records=100, capture_dates=["2026-10-16"], crc=123)
        for changes in ({"capture_dates":["2026-10-15"]},{"regressions":1},{"records":0},{"capture_dates":["2026-10-16","2026-10-17"]},{"status":"unsupported format"}):
            self.assertEqual(candidates({"archive":[dict(valid, **changes)]},{"2026-10-15"}),[])
        result=candidates({"archive":[valid]},{"2026-10-15"})
        self.assertEqual(len(result),1)
        self.assertFalse(result[0]["eligible_for_backtest"])
        self.assertFalse(result[0]["exchange_session_verified"])

if __name__ == "__main__":
    unittest.main()
