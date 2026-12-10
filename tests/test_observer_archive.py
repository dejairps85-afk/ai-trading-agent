import tempfile
import unittest
from pathlib import Path
from datetime import datetime,timedelta,timezone
from futures_lab.session_observer import SessionObserver,TradeEvent
from futures_lab.observer_archive import ObserverArchive

class ObserverArchiveTests(unittest.TestCase):
    def report(self):
        o=SessionObserver(symbol="WINZ26",session_date="2026-12-03",response_settings=dict(observation_ms=100,latency_ms=10,horizon_ms=100))
        o.connection(login=True,market=True,license_valid=True)
        t=datetime(2026,12,3,14,tzinfo=timezone.utc)
        for i,ms in enumerate((0,90,110,200,210)):o.publish(TradeEvent("WINZ26",str(i),t+timedelta(milliseconds=ms),100+i,50,"buy"))
        return o.finish()
    def test_persistence_and_duplicate(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"memory.sqlite"
            a=ObserverArchive(p);r=self.report()
            self.assertTrue(a.append(r)["inserted"])
            self.assertFalse(a.append(r)["inserted"])
            a.close()
            a=ObserverArchive(p)
            self.assertEqual(list(a.reports()),[r])
            self.assertEqual(a.inventory()["independent_sessions_confirmed"],0)
            a.close()
    def test_multiple_reports_same_day_not_independent(self):
        a=ObserverArchive(":memory:");r=self.report();a.append(r)
        r["processed_trades"]+=1;a.append(r)
        self.assertEqual(a.inventory()["archived_reports"],2)
        self.assertEqual(a.inventory()["distinct_contract_dates"],1)
        self.assertEqual(a.inventory()["independent_sessions_confirmed"],0);a.close()
    def test_invalid_permissions(self):
        a=ObserverArchive(":memory:");r=self.report();r["order_permission"]=True
        with self.assertRaises(ValueError):a.append(r)
        a.close()
    def test_corruption_detected(self):
        a=ObserverArchive(":memory:");a.append(self.report())
        with a.db:a.db.execute("UPDATE observer_reports SET payload='{}'")
        with self.assertRaises(ValueError):a.inventory()
        a.close()
    def test_count_mismatch(self):
        a=ObserverArchive(":memory:");r=self.report();r["study"]["completed_windows"]+=1
        with self.assertRaises(ValueError):a.append(r)
        a.close()
    def test_failed_report_retained_without_study(self):
        o=SessionObserver(symbol="WINZ26",session_date="2026-12-03")
        a=ObserverArchive(":memory:");a.append(o.finish())
        self.assertEqual(a.inventory()["failed_reports"],1)
        self.assertEqual(a.inventory()["valid_reports"],0);a.close()
