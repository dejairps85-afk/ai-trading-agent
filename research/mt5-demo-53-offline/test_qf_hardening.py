"""Regression tests for the executor hardening (demo only, no MT5 import).

Covers: broker return-code reconciliation, entry order -> position identifier
(the history API takes an ORDER ticket), identifier vs ticket, time stop,
forced flat of an unprotected position, demo guard re-checked before a close,
no blind resend of an ambiguous exit, persistent exit recovery and alerts,
refusal to touch foreign positions, and stage timestamps in the ledger.

The broker stub follows the real MetaTrader5 history API: `ticket` filters by
DEAL_ORDER and `position` by DEAL_POSITION_ID. The base TestCase module is
imported as a module so unittest does not re-run its cases here.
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
import test_qf_demo_integrated as base


class FlowApi(base.Api):
    """Stateful broker stub: positions, history and close orders are real."""

    def __init__(self):
        super().__init__()
        self.live = None            # position currently open, if any
        self.deals = []             # exit deals visible in history
        self.close_requests = []
        self.close_script = []      # retcodes for successive close requests
        self.entry_deal = NS(ticket=11, order=10, position_id=99, magic=MAGIC,
                             symbol=MINI, entry=0, volume=1.0, type=0,
                             profit=0, commission=0, swap=0, fee=0)
        self.entry_visible = False
        self.open_on_send = True
        self.after_entry = None     # hook run right after an entry is sent

    def order_send(self, req):
        if "position" in req:       # closing request
            self.close_requests.append(req)
            self.sent.append(req)
            code = self.close_script.pop(0) if self.close_script else 10009
            if code == 10009:       # only a DONE reply really closes it
                pid = getattr(self.live, "identifier", None) or req["position"]
                self.live = None
                self.deals.append(NS(
                    ticket=56, order=12, position_id=pid, magic=MAGIC,
                    symbol=MINI, entry=1, volume=1.0, type=1, profit=0,
                    commission=0, swap=0, fee=0))
            return NS(retcode=code, order=12, deal=56)
        self.sent.append(req)
        if self.ret is not None and self.ret.retcode not in REJECTED_RETCODES:
            self.entry_visible = True
        if self.ret is not None and self.open_on_send \
                and self.ret.retcode not in REJECTED_RETCODES:
            self.live = NS(magic=MAGIC, symbol=MINI, sl=5696., tp=5704.5,
                           volume=1.0, ticket=99, type=0)
        if self.after_entry:
            self.after_entry()
        return self.ret

    def positions_get(self):
        return [self.live] if self.live else []

    def history_deals_get(self, a=None, b=None, *, ticket=None, position=None):
        deals = ([self.entry_deal] if self.entry_visible else []) + self.deals
        if ticket is not None:      # ORDER ticket, like the real API
            return [d for d in deals if d.order == ticket]
        if position is not None:    # DEAL_POSITION_ID
            return [d for d in deals if d.position_id == position]
        return deals


class Hardening(unittest.TestCase):
    # Reuse the native-journal writer of the integrated tests without
    # inheriting (and re-running) its test cases.
    write_native = base.Integrated.write_native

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

    # -- position identifier from the entry ORDER ---------------------------
    def test_identifier_comes_from_entry_order_not_deal_ticket(self):
        self.api.entry_visible = True
        self.assertEqual(self.runner._identifier_from_order(10, 11), 99)
        self.assertEqual(self.runner._identifier_from_order(10, 0), 99)
        # Querying with the DEAL ticket (the earlier bug) finds nothing.
        self.assertIsNone(self.runner._identifier_from_order(11, 11))
        self.assertIsNone(self.runner._identifier_from_order(10, 404))
        self.assertIsNone(self.runner._identifier_from_order(0, 0))

    def test_unknown_order_is_retried_a_bounded_number_of_times(self):
        calls = []
        self.api.history_deals_get = lambda *a, **k: calls.append(k) or None
        runner = self.make_runner(history_retries=3)
        self.assertIsNone(runner._identifier_from_order(10, 11))
        self.assertEqual(len(calls), 3)
        self.assertTrue(all(k == {"ticket": 10} for k in calls))

    def test_foreign_deal_never_gives_an_identifier(self):
        self.api.entry_visible = True
        self.api.entry_deal.magic = 1
        self.assertIsNone(self.runner._identifier_from_order(10, 11))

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
                         "uncertain_supervise_timeout")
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
        # The first run stops (account disconnected) with the position open:
        # nothing was flattened, the deadline is in the ledger.
        self.api.after_entry = lambda: setattr(self.api.t, "connected", False)
        self.assertEqual(self.runner.run_once(self.journal),
                         "uncertain_disconnected")
        key = self.runner._state()[0]
        self.assertEqual(self.runner._exit_deadline(key), NOW + 11.6)
        self.assertEqual(self.api.close_requests, [])
        self.api.t.connected = True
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
                           ticket=99, type=0)
        self.assertEqual(self.runner.supervise("k", position_ticket=99),
                         "closed_reconciled_flat")
        self.assertEqual(len(self.api.close_requests), 1)

    def test_unprotected_close_refused_is_persistent_and_alerts(self):
        self.api.live = NS(magic=MAGIC, symbol=MINI, sl=0., tp=0., volume=1.0,
                           ticket=99, type=0)
        self.api.order_check = lambda req: NS(retcode=10013)
        runner = self.make_runner(exit_retry_seconds=0, max_close_attempts=2)
        out = runner.supervise("k", position_ticket=99)
        self.assertEqual(out, "uncertain_exit_close_attempts_exhausted")
        self.assertEqual(self.api.close_requests, [])
        events = [e for e, _ in self.journal_events()]
        self.assertIn("ALERT_uncertain_exit_close_attempts_exhausted", events)
        # The stop is persistent: a restart resumes recovery, not a new entry.
        self.assertEqual(runner._state()[1],
                         "uncertain_exit_close_attempts_exhausted")

    def test_foreign_position_is_never_closed(self):
        self.api.live = NS(magic=1, symbol=MINI, sl=0., tp=0., volume=1.0,
                           ticket=7, type=0)
        out = self.runner.supervise("k")
        self.assertEqual(out, "uncertain_foreign_position")
        self.assertEqual(self.api.close_requests, [])

    def test_close_refused_when_not_armed(self):
        runner = self.make_runner(armed=False)
        res = runner.dispatcher.close_position(
            NS(magic=MAGIC, symbol=MINI, volume=1.0, ticket=99, type=0))
        self.assertEqual(res.status, "disabled")

    def test_close_refused_on_real_account(self):
        self.api.a.trade_mode = 2
        res = self.runner.dispatcher.close_position(
            NS(magic=MAGIC, symbol=MINI, volume=1.0, ticket=99, type=0))
        self.assertEqual(res.status, "not_verified_demo")
        self.assertEqual(self.api.close_requests, [])

    def test_close_attempts_are_limited(self):
        self.api.live = NS(magic=MAGIC, symbol=MINI, sl=0., tp=0., volume=1.0,
                           ticket=99, type=0)
        self.api.close_script = [10006, 10006, 10006]
        runner = self.make_runner(max_close_attempts=2, exit_retry_seconds=0,
                                  max_supervise_seconds=0.5)
        self.assertEqual(runner.supervise("k", position_ticket=99),
                         "uncertain_exit_close_attempts_exhausted")
        self.assertEqual(len(self.api.close_requests), 2)

    # -- ambiguous exits are reconciled, never resent blindly ---------------
    def unprotected(self, **kw):
        return NS(magic=MAGIC, symbol=MINI, sl=0., tp=0., volume=1.0,
                  ticket=99, type=0, **kw)

    def test_ambiguous_exit_is_not_resent_while_position_is_visible(self):
        for code in (10008, 10010, 10011, 10012, 10031, 19999):
            with self.subTest(code=code):
                d = tempfile.TemporaryDirectory()
                self.addCleanup(d.cleanup)
                self.ledger = Path(d.name) / "state.sqlite"
                self.api = FlowApi()
                self.api.live = self.unprotected()
                self.api.close_script = [code]
                runner = self.make_runner(exit_retry_seconds=0)
                out = runner.supervise("k", position_ticket=99)
                self.assertEqual(out, "uncertain_supervise_timeout")
                self.assertEqual(len(self.api.close_requests), 1)

    def test_ambiguous_exit_recovers_after_reconcile_window(self):
        self.api.live = self.unprotected()
        self.api.close_script = [10012, 10009]
        runner = self.make_runner(exit_retry_seconds=0)
        self.assertEqual(runner.supervise("k", position_ticket=99),
                         "uncertain_supervise_timeout")
        self.assertEqual(len(self.api.close_requests), 1)
        # Restart later: no order pending and no exit deal => provably not
        # executed, so exactly one more close is allowed.
        self.t[0] = NOW + 30
        again = self.make_runner(exit_retry_seconds=0)
        self.assertEqual(again.run_once(self.journal), "closed_reconciled_flat")
        self.assertEqual(len(self.api.close_requests), 2)
        events = [e for e, _ in self.journal_events()]
        self.assertIn("exit_ambiguity_cleared", events)

    def test_ambiguous_exit_with_exit_deal_is_never_resent(self):
        self.api.live = self.unprotected()
        self.api.close_script = [10012]
        runner = self.make_runner(exit_retry_seconds=0)
        runner.supervise("k", position_ticket=99)
        # The close did execute at the broker after the timeout.
        self.api.live = None
        self.api.deals.append(NS(ticket=58, order=14, position_id=99, magic=MAGIC,
                                 symbol=MINI, entry=1, volume=1.0, type=1,
                                 profit=0, commission=0, swap=0, fee=0))
        self.t[0] = NOW + 30
        again = self.make_runner()
        self.assertEqual(again.run_once(self.journal), "closed_reconciled_flat")
        self.assertEqual(len(self.api.close_requests), 1)

    def test_refused_close_is_retried_and_recorded(self):
        self.api.live = self.unprotected()
        self.api.close_script = [10006, 10009]
        runner = self.make_runner(exit_retry_seconds=0)
        self.assertEqual(runner.supervise("k", position_ticket=99),
                         "closed_reconciled_flat")
        self.assertEqual(len(self.api.close_requests), 2)
        states = [json.loads(d)["state"] for e, d in self.journal_events()
                  if e == "flatten_attempt"]
        self.assertEqual(states, ["rejected", "accepted"])

    def test_crash_mid_send_leaves_ambiguous_intent(self):
        self.api.live = self.unprotected()
        runner = self.make_runner(exit_retry_seconds=0)

        def boom(position):
            raise RuntimeError("connection lost mid-send")
        runner.dispatcher.close_position = boom
        out = runner.supervise("k", position_ticket=99)
        self.assertEqual(out, "uncertain_supervise_timeout")
        self.assertEqual({r[1] for r in runner._exit_rows("k")}, {"ambiguous"})
        self.assertEqual(self.api.close_requests, [])

    def test_stale_intent_row_after_hard_crash_is_reconciled(self):
        self.api.live = self.unprotected()
        self.runner._exit_add("k", "time_exit", 99)   # process died after this
        self.t[0] = NOW + 30
        again = self.make_runner(exit_retry_seconds=0)
        self.assertEqual(again.supervise("k", position_ticket=99),
                         "closed_reconciled_flat")
        self.assertEqual(len(self.api.close_requests), 1)

    def test_pending_order_blocks_reconciliation(self):
        self.api.live = self.unprotected()
        self.runner._exit_add("k", "time_exit", 99)
        self.api.orders_get = lambda: [NS(ticket=5)]
        self.t[0] = NOW + 30
        again = self.make_runner(exit_retry_seconds=0)
        again.supervise("k", position_ticket=99)
        self.assertEqual(self.api.close_requests, [])

    # -- demo guard is re-checked right before the close ---------------------
    def test_account_switch_during_order_check_blocks_close(self):
        self.api.live = self.unprotected()
        self.api.post_check = lambda: setattr(self.api.a, "trade_mode", 2)
        res = self.runner.dispatcher.close_position(self.api.live)
        self.assertEqual(res.status, "not_verified_demo")
        self.assertEqual(self.api.close_requests, [])
        self.assertEqual(self.api.sent, [])

    def test_account_switch_stops_supervision_with_alert(self):
        self.api.live = self.unprotected()
        self.api.post_check = lambda: setattr(self.api.a, "trade_mode", 2)
        out = self.runner.supervise("k", position_ticket=99)
        self.assertEqual(out, "uncertain_exit_not_verified_demo")
        self.assertEqual(self.api.close_requests, [])
        events = [e for e, _ in self.journal_events()]
        self.assertIn("ALERT_uncertain_exit_not_verified_demo", events)

    def test_position_gone_before_send_is_not_sent(self):
        self.api.live = self.unprotected()
        self.api.post_check = lambda: setattr(self.api, "live", None)
        res = self.runner.dispatcher.close_position(
            NS(magic=MAGIC, symbol=MINI, sl=0., tp=0., volume=1.0, ticket=99,
               type=0))
        self.assertEqual(res.status, "position_gone")
        self.assertEqual(self.api.close_requests, [])

    # -- identifier vs ticket -------------------------------------------------
    def test_identifier_differs_from_ticket_is_supervised_not_dropped(self):
        self.api.live = self.unprotected(identifier=99)
        self.api.live.ticket = 100
        out = self.runner.supervise("k", position_id=99, position_ticket=99)
        self.assertEqual(out, "closed_reconciled_flat")
        self.assertEqual(len(self.api.close_requests), 1)
        self.assertEqual(self.api.close_requests[0]["position"], 100)

    def test_other_identifier_is_a_mismatch_and_never_closed(self):
        self.api.live = self.unprotected(identifier=500)
        self.api.live.ticket = 100
        out = self.runner.supervise("k", position_id=99, position_ticket=99)
        self.assertEqual(out, "uncertain_position_mismatch")
        self.assertEqual(self.api.close_requests, [])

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
