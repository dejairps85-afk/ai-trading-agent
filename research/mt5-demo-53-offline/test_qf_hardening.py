"""Regression tests for the executor hardening (demo only, no MT5 import).

Covers: broker return-code reconciliation, entry deal -> position id, time
stop at the end of the target window, forced flat of an unprotected position,
refusal to touch foreign positions, and stage timestamps in the ledger.
"""
import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace as NS

from demo_dispatch import MAGIC, MINI, REJECTED_RETCODES
from qf_demo_integrated import IntegratedRunner
from test_demo_dispatch import NOW, TERMINAL
import test_qf_demo_integrated as fixtures


class FlowApi(fixtures.Api):
    """Stateful broker stub: positions, history and close orders are real."""

    def __init__(self):
        super().__init__()
        self.live = None            # position currently open, if any
        self.deals = []             # exit/entry deals visible in history
        self.close_requests = []
        self.entry_deal = NS(order=10, ticket=11, position_id=99, magic=MAGIC, symbol=MINI,
                             entry=0, volume=1.0, type=0, profit=0,
                             commission=0, swap=0, fee=0)
        self.open_on_send = True
        self.after_entry = None     # hook run right after an entry is sent

    def order_send(self, req):
        if "position" in req:       # closing request
            self.close_requests.append(req)
            self.sent.append(req)
            self.live = None
            self.deals.append(NS(ticket=56, order=12, position_id=self.entry_deal.position_id,
                                 magic=MAGIC, symbol=MINI, entry=1, volume=1.0,
                                 type=1, profit=0, commission=0, swap=0, fee=0))
            return NS(retcode=10009, order=12, deal=56)
        self.sent.append(req)
        if self.ret is not None and self.open_on_send \
                and self.ret.retcode not in REJECTED_RETCODES:
            self.live = NS(magic=MAGIC, symbol=MINI, sl=5696., tp=5704.5,
                           volume=1.0, identifier=99, ticket=99, type=0)
        if self.after_entry:
            self.after_entry()
        return self.ret

    def positions_get(self):
        return [self.live] if self.live else []

    def history_deals_get(self, a=None, b=None, ticket=None):
        if ticket is not None:
            return [self.entry_deal] if ticket == 10 else []
        return list(self.deals)


class Hardening(unittest.TestCase):
    # Reuse the native-journal writer of the integrated tests without
    # inheriting (and re-running) its test cases.
    write_native = fixtures.Integrated.write_native

    def setUp(self):
        self.d = tempfile.TemporaryDirectory()
        self.addCleanup(self.d.cleanup)
        self.dir = Path(self.d.name)
        self.ledger = self.dir / "state.sqlite"
        self.journal = self.dir / "signals.jsonl"
        self.write_native(probability=0.53, persisted=NOW - .4)
        self.t = [NOW]
        self.api = FlowApi()
        self.runner = self.make_runner()

    def make_runner(self, **kw):
        args = dict(login=777, ledger=self.ledger, terminal_data_path=TERMINAL,
                    clock=lambda: self.t[0], armed=True,
                    authorized_session="2026-12-17", clock_verified=True,
                    poll_seconds=0.01, max_supervise_seconds=0.2)
        args.update(kw)
        return IntegratedRunner(self.api, **args)

    def journal_events(self):
        with closing(sqlite3.connect(self.ledger)) as db:
            return db.execute(
                "SELECT event, detail FROM integrated_journal ORDER BY seq"
            ).fetchall()

    # -- broker return codes -------------------------------------------
    def test_refused_retcode_is_no_entry_and_not_supervised(self):
        self.api.ret = NS(retcode=10006, order=0, deal=0)
        out = self.runner.run_once(self.journal)
        self.assertEqual(out, "no_entry_retcode_10006")
        self.assertIsNone(self.api.live)
        self.assertEqual(self.runner._state()[1], "waiting_signal")

    def test_unconfirmed_retcodes_are_reconciled_not_dropped(self):
        for code in (10008, 10010, 10011, 10012, 10031, 19999):
            with self.subTest(code=code):
                d = tempfile.TemporaryDirectory()
                self.addCleanup(d.cleanup)
                self.ledger = Path(d.name) / "state.sqlite"
                self.api = FlowApi()
                self.api.open_on_send = False   # order never became a position
                self.api.ret = NS(retcode=code, order=10, deal=0)
                self.runner = self.make_runner()
                out = self.runner.run_once(self.journal)
                self.assertTrue(out.startswith("uncertain"), out)
                self.assertNotIn(
                    out, ("waiting_signal", "no_entry_broker_reply_reconcile"))

    # -- position id from the entry deal -------------------------------
    def test_position_id_comes_from_entry_deal(self):
        self.assertEqual(self.runner._position_from_deal(10, 11), 99)
        self.assertIsNone(self.runner._position_from_deal(0))
        self.assertIsNone(self.runner._position_from_deal(404))

    def test_fast_open_and_close_between_polls_is_reconciled(self):
        # Position never visible in positions_get, but the entry deal and a
        # broker-side exit deal exist: reconcile instead of timing out.
        self.api.open_on_send = False
        self.api.deals.append(NS(ticket=57, order=13, position_id=99,
                                 magic=MAGIC, symbol=MINI, entry=1, volume=1.0,
                                 type=1, profit=0, commission=0, swap=0, fee=0))
        self.assertEqual(self.runner.run_once(self.journal),
                         "closed_reconciled_flat")

    # -- time stop ------------------------------------------------------
    def test_no_time_exit_before_deadline(self):
        # Supervision runs out of time first: the only close is the last
        # resort one, never a "time_exit" before the window has ended.
        self.assertEqual(self.runner.run_once(self.journal),
                         "closed_reconciled_flat")
        reasons = [json.loads(d)["reason"] for e, d in self.journal_events()
                   if e == "flatten_attempt"]
        self.assertEqual(reasons, ["supervise_timeout"])

    def test_time_exit_closes_own_position_at_window_end(self):
        deadline = NOW + 11.6          # target_deadline_epoch of the fixture
        # The window ends only after the entry went out.
        self.api.after_entry = lambda: self.t.__setitem__(0, deadline + 0.01)
        self.assertEqual(self.runner.run_once(self.journal),
                         "closed_reconciled_flat")
        self.assertEqual(len(self.api.close_requests), 1)
        req = self.api.close_requests[0]
        self.assertEqual(req["position"], 99)
        self.assertEqual(req["type"], 1)            # long position -> sell
        self.assertEqual(req["magic"], MAGIC)

    def test_exit_deadline_survives_restart(self):
        self.runner._set_state("restart", "monitoring", position=99, exit_deadline=NOW+11.6)
        self.assertEqual(self.runner._exit_deadline(
            self.runner._state()[0]), NOW + 11.6)
        self.api.live = NS(magic=MAGIC, symbol=MINI, sl=5696., tp=5704.5,
                           volume=1.0, identifier=99, ticket=99, type=0)    # still open
        self.api.close_requests.clear()
        self.t[0] = NOW + 12
        again = self.make_runner()
        self.assertEqual(again.run_once(self.journal), "closed_reconciled_flat")
        self.assertEqual(len(self.api.close_requests), 1)

    def test_deadline_not_inherited_by_another_signal(self):
        self.runner.run_once(self.journal)
        self.assertIsNone(self.runner._exit_deadline("another-signal"))

    # -- protection and foreign positions -------------------------------
    def test_unprotected_position_is_closed(self):
        self.api.open_on_send = False
        self.api.live = NS(magic=MAGIC, symbol=MINI, sl=0., tp=0., volume=1.0,
                           identifier=99, ticket=99, type=0)
        self.assertEqual(self.runner.supervise("k", position_ticket=99),
                         "closed_reconciled_flat")
        self.assertEqual(len(self.api.close_requests), 1)

    def test_unprotected_position_close_failure_is_uncertain(self):
        self.api.live = NS(magic=MAGIC, symbol=MINI, sl=0., tp=0., volume=1.0,
                           identifier=99, ticket=99, type=0)
        self.api.order_check = lambda req: NS(retcode=10013)
        out = self.runner.supervise("k", position_ticket=99)
        self.assertEqual(out, "uncertain_unprotected_position")
        self.assertEqual(self.api.close_requests, [])

    def test_foreign_position_is_never_closed(self):
        self.api.live = NS(magic=1, symbol=MINI, sl=0., tp=0., volume=1.0,
                           ticket=7, type=0)
        out = self.runner.supervise("k")
        self.assertEqual(out, "uncertain_foreign_position")
        self.assertEqual(self.api.close_requests, [])

    def test_close_refused_when_not_armed(self):
        runner = self.make_runner(armed=False)
        res = runner.dispatcher.close_position(
            NS(magic=MAGIC, symbol=MINI, volume=1.0, identifier=99, ticket=99, type=0))
        self.assertEqual(res.status, "disabled")

    def test_close_refused_on_real_account(self):
        self.api.a.trade_mode = 2
        res = self.runner.dispatcher.close_position(
            NS(magic=MAGIC, symbol=MINI, volume=1.0, identifier=99, ticket=99, type=0))
        self.assertEqual(res.status, "not_verified_demo")
        self.assertEqual(self.api.close_requests, [])

    def test_close_attempts_are_limited(self):
        self.api.live = NS(magic=MAGIC, symbol=MINI, sl=0., tp=0., volume=1.0,
                           identifier=99, ticket=99, type=0)
        self.api.order_send = lambda req: NS(retcode=10009, order=1, deal=2)
        runner = self.make_runner(max_close_attempts=2, max_supervise_seconds=0.5)
        # The broker keeps reporting the position: stop after the limit and
        # hand over as uncertain instead of looping on close orders forever.
        self.assertEqual(runner.supervise("k", position_ticket=99),
                         "uncertain_supervise_timeout")
        attempts = [e for e in self.journal_events() if e[0] == "flatten_attempt"]
        self.assertEqual(len(attempts), 1)

    # -- observability ---------------------------------------------------
    def test_stage_timestamps_are_journaled(self):
        self.runner.run_once(self.journal)
        rows = [json.loads(d) for e, d in self.journal_events()
                if e == "dispatch_result"]
        self.assertEqual(len(rows), 1)
        timing = rows[0]["timing"]
        for k in ("feature_cutoff", "persisted", "target_start",
                  "journal_read", "dispatch_done", "cutoff_to_done_s",
                  "persisted_to_done_s"):
            self.assertIn(k, timing)
        self.assertAlmostEqual(timing["cutoff_to_done_s"], 1.0, places=6)

    def test_legacy_ledger_gets_exit_deadline_column(self):
        legacy = Path(self.dir) / "legacy.sqlite"
        with closing(sqlite3.connect(legacy)) as db:
            with db:
                db.execute("CREATE TABLE integrated_state(id INTEGER PRIMARY KEY"
                           " CHECK(id=1), signal_key TEXT, phase TEXT NOT NULL,"
                           " order_id INTEGER, deal_id INTEGER, position_id INTEGER,"
                           " detail TEXT, updated_utc REAL NOT NULL)")
        IntegratedRunner(self.api, login=777, ledger=legacy,
                         terminal_data_path=TERMINAL, clock=lambda: NOW)
        with closing(sqlite3.connect(legacy)) as db:
            cols = [r[1] for r in db.execute("PRAGMA table_info(integrated_state)")]
        self.assertIn("exit_deadline", cols)


if __name__ == "__main__":
    unittest.main()

class Audit(unittest.TestCase):
    setUp = Hardening.setUp
    write_native = Hardening.write_native
    make_runner = Hardening.make_runner

    def live(self):
        self.api.live = NS(magic=MAGIC,symbol=MINI,volume=1.0,identifier=99,
                           ticket=777,type=0,sl=0.,tp=0.)

    def test_account_switch_after_check(self):
        self.live()
        self.api.post_check=lambda: setattr(self.api.a,"trade_mode",2)
        self.assertEqual(self.runner.supervise("k",99),"uncertain_unprotected_position")
        self.assertFalse(self.api.sent)

    def test_different_ticket(self):
        self.live()
        self.assertEqual(self.runner.supervise("k",99),"closed_reconciled_flat")
        self.assertEqual(self.api.sent[0]["position"],777)

    def test_wrong_identifier(self):
        self.live()
        self.assertEqual(self.runner.supervise("k",77),"uncertain_ticket_changed")
        self.assertFalse(self.api.sent)

    def test_ambiguous_restart(self):
        self.live()
        def send(req):
            self.api.sent.append(req)
            return NS(retcode=10012,order=10,deal=0)
        self.api.order_send=send
        self.assertTrue(self.runner.supervise("k",99).startswith("uncertain"))
        self.assertTrue(self.make_runner().run_once(self.journal).startswith("uncertain"))
        self.assertEqual(len(self.api.sent),1)

    def test_disconnect(self):
        self.live()
        self.api.t.connected=False
        self.assertTrue(self.runner.supervise("k",99).startswith("uncertain"))
        self.assertFalse(self.api.sent)

    def test_pending(self):
        self.live()
        self.api.orders_get=lambda:[1]
        self.assertTrue(self.runner.supervise("k",99).startswith("uncertain"))
        self.assertFalse(self.api.sent)

    def test_rejected(self):
        self.live()
        def send(req):
            self.api.sent.append(req)
            return NS(retcode=10006,order=0,deal=0)
        self.api.order_send=send
        self.assertTrue(self.runner.supervise("k",99).startswith("uncertain"))
        self.assertEqual(len(self.api.sent),1)

    def test_unknown_ownership(self):
        self.live()
        self.assertTrue(self.runner.supervise("k").startswith("uncertain"))
        self.assertFalse(self.api.sent)
