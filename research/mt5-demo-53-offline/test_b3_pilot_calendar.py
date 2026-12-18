"""Offline calendar test. An MT5 import or broker call is forbidden."""
import contextlib
from datetime import date, datetime, timedelta
import io
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from demo_dispatch import Blocked, Dispatcher, SESSION_TZ, parse_authorized_session
import qf_demo_integrated

PATH = r"C:\ClearDemo"
class FakeAPI:
    def account_info(self):
        return SimpleNamespace(login=1, server='ClearInvestimentos-DEMO',
                               trade_mode=0, currency='BRL', trade_allowed=True,
                               trade_expert=True)
    def terminal_info(self):
        return SimpleNamespace(path=PATH, connected=True, trade_allowed=True,
                               tradeapi_disabled=False)
    def positions_get(self): return ()
    def orders_get(self): return ()
    def order_check(self, *_): raise AssertionError("broker call")
    def order_send(self, *_): raise AssertionError("broker call")

class B3PilotCalendarTest(unittest.TestCase):
    def status(self, day, auth, hour=10, minute=0):
        t = datetime(2026,12,day,hour,minute,tzinfo=SESSION_TZ).timestamp()
        runner = Dispatcher(FakeAPI(),1,'unused.sqlite',lambda:t,
                            terminal_path=PATH,authorized_session=auth,armed=False)
        with self.assertRaises(Blocked) as cm:
            runner._ready(SimpleNamespace(clock_verified=False))
        return str(cm.exception)
    def test_exact_authorized_date_reaches_next_guard(self):
        self.assertEqual(self.status(21,'2026-12-21'),'unverified_clock')
        self.assertEqual(self.status(30,date(2026,12,30)),'unverified_clock')
    def test_closed_dates(self):
        for day in (19,20,24,25,26,27,31):
            with self.subTest(day=day):
                self.assertEqual(self.status(day,date(2026,12,day)),
                                 'outside_authorized_session')
    def test_after_reviewed_period_blocks_even_weekdays(self):
        for date_text in ('2027-01-01','2027-01-04','2026-12-16'):
            self.assertIsNone(parse_authorized_session(date_text))
    def test_no_session_reuse_or_default(self):
        self.assertEqual(self.status(22,'2026-12-21'),'outside_authorized_session')
        self.assertEqual(self.status(21,None),'outside_authorized_session')
    def test_original_pilot_hours_unchanged(self):
        day='2026-12-21'
        self.assertEqual(self.status(21,day,9,14),'outside_authorized_session')
        self.assertEqual(self.status(21,day,9,15),'unverified_clock')
        self.assertEqual(self.status(21,day,13,54),'unverified_clock')
        self.assertEqual(self.status(21,day,13,55),'outside_authorized_session')
    def test_armed_cli_rejects_holiday_before_mt5_import(self):
        args=['run','--signal-journal','unused','--ledger','unused',
              '--terminal-executable','unused','--terminal-data-path','unused',
              '--login','1','--armed-demo','--authorized-session','2026-12-24']
        with patch('sys.argv',args), contextlib.redirect_stderr(io.StringIO()) as err:
            with self.assertRaises(SystemExit) as cm:
                qf_demo_integrated.main()
        self.assertEqual(cm.exception.code,2)
        self.assertIn('reviewed B3 pilot calendar',err.getvalue())
