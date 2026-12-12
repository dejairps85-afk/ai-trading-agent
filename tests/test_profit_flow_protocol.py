import unittest
from datetime import date, datetime, timedelta
from futures_lab.profit_flow_protocol import freeze_flow_protocol, audit_registered_coverage, _digest


class ProfitFlowProtocolTests(unittest.TestCase):
    cutoff = date(2026,12,11)
    dates = tuple(date(2027,1,1)+timedelta(days=i) for i in range(30))

    def freeze(self, days=None, **kw):
        return freeze_flow_protocol(inspected_through=self.cutoff,
                                    sessions=self.dates if days is None else days, **kw)

    def test_deterministic_and_fixed_primary(self):
        a=self.freeze()
        self.assertEqual(a,self.freeze(iter(self.dates)))
        self.assertEqual((a["primary_bucket_seconds"],a["primary_latency_seconds"],
                          a["primary_horizon_seconds"]),(10,1,10))
        self.assertFalse(a["training_approved"])

    def test_seen_duplicate_unordered_and_short_rejected(self):
        for days in ((self.cutoff,)+self.dates, self.dates[::-1],
                     self.dates+(self.dates[-1],),self.dates[:-1],
                     (datetime(2027,1,1),)+self.dates[1:]):
            with self.subTest(days=days),self.assertRaises(ValueError):
                self.freeze(days)
        with self.assertRaises(ValueError):
            self.freeze(minimum_sessions=29)

    def test_missing_and_unregistered_dates(self):
        p=self.freeze()
        r=audit_registered_coverage(p,self.dates[:-1]+(self.cutoff,))
        self.assertEqual(r["registered_sessions"],30)
        self.assertEqual(r["missing_registered_dates"],[self.dates[-1].isoformat()])
        self.assertEqual(r["unregistered_dates"],[self.cutoff.isoformat()])
        self.assertFalse(r["all_registered_dates_present"])
        self.assertFalse(r["order_permission"])

    def test_complete_inventory_is_not_training_approval(self):
        r=audit_registered_coverage(self.freeze(),reversed(self.dates))
        self.assertTrue(r["all_registered_dates_present"])
        self.assertFalse(r["complete_session_verified"])
        self.assertFalse(r["training_approved"])
        self.assertFalse(r["independence_verified"])

    def test_changed_setting_and_rehashed_setting_rejected(self):
        p=self.freeze()
        p["primary_horizon_seconds"]=60
        with self.assertRaises(ValueError):
            audit_registered_coverage(p,self.dates)
        del p["protocol_sha256"]
        p["protocol_sha256"]=_digest(p)
        with self.assertRaises(ValueError):
            audit_registered_coverage(p,self.dates)

    def test_duplicate_inventory_rejected(self):
        with self.assertRaises(ValueError):
            audit_registered_coverage(self.freeze(),self.dates+(self.dates[0],))


if __name__ == "__main__":
    unittest.main()
