import tempfile
import unittest
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace as NS

from demo_dispatch import Dispatcher, Inputs, parse_authorized_session
from gate import Signal, DIRECTIONAL_MODEL, DIRECTIONAL_TARGET

TERMINAL = r"D:\demo-only-terminal"
NOW = datetime(2026, 12, 17, 14, tzinfo=timezone.utc).timestamp()
SIG = Signal("2026-12-17:123", DIRECTIONAL_MODEL, DIRECTIONAL_TARGET, 1, .53, NOW-.4, NOW+1, True)
INPUT = Inputs(SIG, NOW-.8, NOW-1.4, True)


class Stub:
    TRADE_ACTION_DEAL, ORDER_TYPE_BUY, ORDER_TYPE_SELL, ORDER_FILLING_FOK, ORDER_TIME_DAY = 1, 0, 1, 0, 1
    def __init__(self):
        self.a = NS(server="ClearInvestimentos-DEMO", trade_mode=0, login=777,
                    currency="BRL", trade_allowed=True, trade_expert=True)
        self.t = NS(connected=True, path=str(TERMINAL), trade_allowed=True, tradeapi_disabled=False)
        self.q = NS(bid=5700., ask=5700.5, time_msc=int((NOW-1-10800)*1000))
        self.s = NS(visible=True,trade_mode=4,trade_tick_size=.5,trade_stops_level=0,
                    point=.001,filling_mode=3,order_mode=127,volume_min=1,volume_max=99,volume_step=1)
        self.sent=[]; self.checked=[]; self.post_check=lambda: None
        self.ret=NS(retcode=10009, order=10, deal=11)
        self.pending=[]; self.history=[]
    def account_info(self): return self.a
    def terminal_info(self): return self.t
    def positions_get(self): return []
    def orders_get(self): return self.pending
    def symbol_info_tick(self, sym): return self.q
    def symbol_info(self, sym): return self.s
    def history_deals_get(self, a, b): return self.history
    def order_check(self, req):
        self.checked.append(req)
        self.post_check()
        return NS(retcode=0)
    def order_send(self, req):
        self.sent.append(req)
        return self.ret


class Demo(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.TemporaryDirectory()
        self.addCleanup(self.d.cleanup)
        self.p=Path(self.d.name)/"dispatch.sqlite"
        self.a=Stub()
        self.x=Dispatcher(self.a,777,self.p,lambda:NOW,terminal_path=TERMINAL,authorized_session="2026-12-17",armed=True)
    def test_buy_and_restart(self):
        self.assertEqual(self.x.submit(INPUT).retcode,10009)
        self.assertEqual(self.a.sent[0]["type"],0)
        self.assertEqual(self.a.sent[0]["sl"],5696)
        x=Dispatcher(self.a,777,self.p,lambda:NOW,terminal_path=TERMINAL,authorized_session="2026-12-17",armed=True)
        self.assertEqual(x.submit(replace(INPUT,signal=replace(SIG,key="other"))).status,"already_reserved")
        self.assertEqual(len(self.a.sent),1)
    def test_sell(self):
        self.assertEqual(self.x.submit(replace(INPUT,signal=replace(SIG,side=-1))).retcode,10009)
        self.assertEqual(self.a.sent[0]["type"],1)
        self.assertEqual(self.a.sent[0]["sl"],5704.5)
    def test_real_reject(self):
        self.a.a.trade_mode=2
        self.assertEqual(self.x.submit(INPUT).status,"not_verified_demo")
        self.assertFalse(self.a.checked or self.a.sent)
    def test_wrong_demo_id(self):
        self.a.a.login=99
        self.assertEqual(self.x.submit(INPUT).status,"not_verified_demo")
    def test_stale_context(self):
        self.assertEqual(self.x.submit(replace(INPUT,full_input_utc=NOW-2.01)).status,"stale_input_DOLF27")
    def test_no_protection(self):
        self.a.s.order_mode=1
        self.assertEqual(self.x.submit(INPUT).status,"broker_protection_or_contract_unverified")
    def test_disconnect_between_check_and_send(self):
        self.a.post_check=lambda:setattr(self.a.t,"connected",False)
        self.assertEqual(self.x.submit(INPUT).status,"disconnected")
        self.assertFalse(self.a.sent)
    def test_switch_after_check(self):
        self.a.post_check=lambda:setattr(self.a.a,"trade_mode",2)
        self.assertEqual(self.x.submit(INPUT).status,"not_verified_demo")
        self.assertFalse(self.a.sent)
    def test_unresolved_send(self):
        self.a.ret=None
        self.assertEqual(self.x.submit(INPUT).status,"send_unknown_do_not_retry")
        self.assertEqual(self.x.submit(replace(INPUT,signal=replace(SIG,key="next"))).status,"already_reserved")
        self.assertEqual(len(self.a.sent),1)
    def test_unknown_or_pending(self):
        for state, want in [(None,"state_unknown"),([1],"not_flat")]:
            self.a.pending=state
            self.assertEqual(self.x.submit(INPUT).status,want)
    def test_disabled_default(self):
        self.assertEqual(Dispatcher(self.a,777,self.p,lambda:NOW,terminal_path=TERMINAL,authorized_session="2026-12-17").submit(INPUT).status,"disabled")
    def test_aged_quote(self):
        self.a.q.time_msc -= 1100
        self.assertEqual(self.x.submit(INPUT).status,"stale_quote")
    def test_loss_budget(self):
        self.a.history=[NS(type=1,profit=-190,commission=0,swap=0,fee=0,entry=1)]
        self.assertEqual(self.x.submit(INPUT).status,"daily_loss_budget")

    def _dispatcher(self, authorized_session, clock=lambda: NOW):
        return Dispatcher(self.a,777,self.p,clock,terminal_path=TERMINAL,
                          authorized_session=authorized_session,armed=True)
    def test_missing_authorized_session_blocks(self):
        x=Dispatcher(self.a,777,self.p,lambda:NOW,terminal_path=TERMINAL,armed=True)
        self.assertEqual(x.submit(INPUT).status,"outside_authorized_session")
        self.assertFalse(self.a.checked or self.a.sent)
    def test_invalid_authorized_session_blocks(self):
        for bad in ("", "17/12/2026", "2026-2-7", "2026-13-01", 20261217, None):
            self.assertIsNone(parse_authorized_session(bad), bad)
            self.assertEqual(self._dispatcher(bad).submit(INPUT).status,
                             "outside_authorized_session")
        self.assertFalse(self.a.checked or self.a.sent)
    def test_old_authorized_session_blocks(self):
        self.assertEqual(self._dispatcher("2026-12-16").submit(INPUT).status,
                         "outside_authorized_session")
        self.assertFalse(self.a.sent)
    def test_future_authorized_session_blocks(self):
        self.assertEqual(self._dispatcher("2026-12-18").submit(INPUT).status,
                         "outside_authorized_session")
        self.assertFalse(self.a.sent)
    def test_weekend_authorized_session_blocks(self):
        # 2026-12-19 is a Saturday: even a matching clock stays blocked.
        sat=datetime(2026,12,19,14,tzinfo=timezone.utc).timestamp()
        self.a.q.time_msc=int((sat-1-10800)*1000)
        sig=replace(SIG,persisted_utc=sat-.4,deadline_utc=sat+1)
        inp=Inputs(sig,sat-.8,sat-1.4,True)
        x=self._dispatcher("2026-12-19",clock=lambda:sat)
        self.assertEqual(x.submit(inp).status,"outside_authorized_session")
        self.assertFalse(self.a.checked or self.a.sent)
    def test_authorized_session_accepts_date_object(self):
        from datetime import date
        x=self._dispatcher(date(2026,12,17))
        self.assertEqual(x.submit(INPUT).retcode,10009)

    def test_wrong_terminal(self):
        self.a.t.path = r"D:\another-terminal"
        self.assertEqual(self.x.submit(INPUT).status,"not_verified_demo")
    def test_final_freshness_after_checks(self):
        times = iter((NOW, NOW, NOW+2))
        x=Dispatcher(self.a,777,self.p,lambda:next(times),terminal_path=TERMINAL,authorized_session="2026-12-17",armed=True)
        self.assertEqual(x.submit(INPUT).status,"expired_before_send")
        self.assertFalse(self.a.sent)
