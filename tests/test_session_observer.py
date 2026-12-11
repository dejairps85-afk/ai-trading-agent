import unittest
from datetime import datetime,timedelta,timezone
from futures_lab.session_observer import SessionObserver,TradeEvent

class SessionObserverTests(unittest.TestCase):
    def observer(self,capacity=10):
        o=SessionObserver(symbol="WINZ26",session_date="2026-12-03",capacity=capacity,response_settings=dict(observation_ms=100,latency_ms=10,horizon_ms=100))
        self.assertTrue(o.connection(login=True,market=True,license_valid=True))
        return o
    def event(self,i,ms):
        return TradeEvent("WINZ26",str(i),datetime(2026,12,3,14,tzinfo=timezone.utc)+timedelta(milliseconds=ms),100+i,50,"buy")
    def test_complete_observation_no_orders(self):
        o=self.observer()
        for i,ms in enumerate((0,90,110,200,210)):self.assertTrue(o.publish(self.event(i,ms)))
        r=o.finish()
        self.assertTrue(r["structurally_valid"])
        self.assertEqual(r["study"]["completed_windows"],1)
        self.assertFalse(r["order_permission"])
    def test_overflow_invalidates_entire_report(self):
        o=self.observer(1)
        self.assertTrue(o.publish(self.event(1,0)))
        self.assertFalse(o.publish(self.event(2,90)))
        self.assertIsNone(o.finish()["study"])
    def test_disconnect_cannot_resume(self):
        o=self.observer()
        o.publish(self.event(1,0))
        o.drain()
        self.assertFalse(o.connection(login=True,market=False,license_valid=True))
        self.assertFalse(o.connection(login=True,market=True,license_valid=True))
        self.assertIsNone(o.finish()["study"])
    def test_duplicate_invalidates(self):
        o=self.observer()
        e=self.event(1,0)
        o.publish(e);o.publish(e)
        self.assertFalse(o.finish()["structurally_valid"])
    def test_out_of_order_invalidates(self):
        o=self.observer()
        o.publish(self.event(1,90));o.publish(self.event(2,0))
        self.assertIsNone(o.finish()["study"])
