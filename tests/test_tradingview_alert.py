import unittest
from datetime import datetime,timedelta,timezone
from futures_lab.tradingview_alert import parse_alert

class AlertTests(unittest.TestCase):
    def parse(self,**changes):
        payload=dict(symbol="WINZ26",bar_close="2026-11-30T13:00:00Z",
                     direction=1,interval_minutes=5,confirmed=True)
        payload.update(changes)
        return parse_alert(payload,received_at=datetime(2026,11,30,13,0,5,tzinfo=timezone.utc),
                           max_age=timedelta(seconds=30))
    def test_valid(self):
        r=self.parse()
        self.assertEqual(r.direction,1)
        self.assertFalse(r.live_approved)
        self.assertFalse(r.training_approved)
    def test_identity(self):
        self.assertEqual(self.parse().identity,self.parse(direction=-1).identity)
        self.assertEqual(self.parse().identity,self.parse(bar_close="2026-11-30T10:00:00-03:00").identity)
    def test_invalid(self):
        for changes in (dict(symbol="WIN1!"),dict(confirmed=False),dict(direction=True),
                        dict(bar_close="2026-11-30T13:01:00Z"),
                        dict(bar_close="2026-11-30T12:59:00Z"),
                        dict(bar_close="2026-11-30T13:00:00"),dict(extra=1)):
            with self.subTest(changes=changes),self.assertRaises(ValueError):
                self.parse(**changes)
