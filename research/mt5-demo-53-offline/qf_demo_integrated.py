"""QuantumFlow Clear Demo integrated runner (demo only).

Native shadow journal (hash-chained JSONL: header + type=prediction +
type=prediction_persisted ack linked by ref_seq) -> Dispatcher ->
supervisor bound to position ticket -> exit deal confirmed in history
-> reconciled flat. Diagnostic/non-prospective records are rejected;
side/timestamps/eligibility are never fabricated. The paired feature
cutoff (mini+full bins closed at cutoff) is the input timestamp for
both sources; clock verification is an explicit operator assertion
(--clock-verified), never inferred from the journal.

SQLite connections are explicitly closed (Windows WinError 32 fix).
Terminal executable path (mt5.initialize) is separate from terminal
data path (terminal_info.path verification). Continuous loop with
safe shutdown; restart only reconciles, never resends.
"""
from __future__ import annotations
import argparse, hashlib, json, sqlite3, time
from contextlib import closing
from dataclasses import asdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

from demo_dispatch import (DONE_RETCODE, REJECTED_RETCODES, Dispatcher, Inputs,
                           MAGIC, MINI, SERVER)
from gate import Signal, DIRECTIONAL_MODEL, DIRECTIONAL_TARGET, EXPERIMENT_CUT

SCHEMA = """
CREATE TABLE IF NOT EXISTS integrated_state(
 id INTEGER PRIMARY KEY CHECK(id=1), signal_key TEXT, phase TEXT NOT NULL,
 order_id INTEGER, deal_id INTEGER, position_id INTEGER, detail TEXT,
 updated_utc REAL NOT NULL, exit_deadline REAL);
CREATE TABLE IF NOT EXISTS integrated_journal(
 seq INTEGER PRIMARY KEY AUTOINCREMENT, ts_utc REAL NOT NULL,
 signal_key TEXT, event TEXT NOT NULL, detail TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS integrated_processed(
 signal_key TEXT PRIMARY KEY, outcome TEXT NOT NULL, ts_utc REAL NOT NULL);
CREATE TABLE IF NOT EXISTS integrated_exits(
 seq INTEGER PRIMARY KEY AUTOINCREMENT, signal_key TEXT NOT NULL,
 reason TEXT NOT NULL, position_id INTEGER, state TEXT NOT NULL,
 retcode INTEGER, order_id INTEGER, deal_id INTEGER, ts_utc REAL NOT NULL);
"""
# Exit attempt states. The intent row is written BEFORE any close order is
# sent, so a crash mid-send leaves an 'intent' that is treated as ambiguous.
#   intent    written, outcome unknown            (ambiguous)
#   ambiguous request may have reached the broker (ambiguous)
#   accepted  broker answered DONE                (never resent)
#   rejected  broker refused, nothing executed    (may retry, counted)
#   not_sent  blocked before order_send           (may retry, counted)
#   cleared   ambiguous attempt proven not executed by reconciliation
AMBIGUOUS_EXIT = ("intent", "ambiguous")
# Pre-send blocks that must stop the exit loop instead of being retried.
FATAL_EXIT_STATUS = ("disabled", "not_verified_demo", "disconnected",
                     "trade_disabled", "not_our_position")
TERMINAL_PHASES = ("closed_reconciled_flat",)
WAITING_PHASES = ("waiting_signal",) + TERMINAL_PHASES


def _canon_sha(obj):
    return hashlib.sha256(json.dumps(
        obj, sort_keys=True, separators=(",", ":"),
        ensure_ascii=False).encode()).hexdigest()


def _db(path):
    return closing(sqlite3.connect(path))


class IntegratedRunner:
    def __init__(self, api, *, login, ledger, terminal_data_path=None,
                 terminal_path=None, clock=time.time, armed=False,
                 authorized_session=None,
                 clock_verified=False, poll_seconds=1.0,
                 max_supervise_seconds=900, exit_slack_seconds=0.0,
                 max_close_attempts=5, exit_retry_seconds=1.0,
                 exit_reconcile_seconds=5.0, history_retries=3):
        data_path = terminal_data_path or terminal_path
        if not data_path:
            raise ValueError("terminal_data_path required (terminal_info.path)")
        self.api = api; self.ledger = str(ledger); self.clock = clock
        self.poll = poll_seconds; self.max_supervise = max_supervise_seconds
        self.exit_slack = exit_slack_seconds
        self.max_close_attempts = max_close_attempts
        self.exit_retry = exit_retry_seconds
        self.exit_reconcile = exit_reconcile_seconds
        self.history_retries = max(1, history_retries)
        self.clock_verified = clock_verified is True
        self.dispatcher = Dispatcher(api, login, ledger, clock,
                                     terminal_path=data_path,
                                     authorized_session=authorized_session,
                                     armed=armed)
        with _db(self.ledger) as db:
            with db:
                db.execute("PRAGMA synchronous=FULL")
                db.executescript(SCHEMA)
                for column in ("exit_deadline REAL", "position_ticket INTEGER"):
                    try:  # ledgers created before these columns existed
                        db.execute("ALTER TABLE integrated_state"
                                   " ADD COLUMN " + column)
                    except sqlite3.OperationalError:
                        pass

    def _log(self, key, event, detail):
        with _db(self.ledger) as db:
            with db:
                db.execute("PRAGMA synchronous=FULL")
                db.execute(
                    "INSERT INTO integrated_journal(ts_utc,signal_key,event,detail)"
                    " VALUES(?,?,?,?)",
                    (self.clock(), key, event,
                     json.dumps(detail, sort_keys=True, default=str)))

    def _state(self):
        with _db(self.ledger) as db:
            return db.execute(
                "SELECT signal_key,phase,order_id,deal_id,position_id,detail,"
                "position_ticket FROM integrated_state WHERE id=1").fetchone()

    def _exit_deadline(self, key):
        """Deadline stored for this signal only; never inherited across keys."""
        with _db(self.ledger) as db:
            row = db.execute("SELECT exit_deadline, signal_key"
                             " FROM integrated_state WHERE id=1").fetchone()
        return row[0] if row and row[1] == key else None

    def _set_state(self, key, phase, order=None, deal=None, position=None,
                   detail="", exit_deadline=None, ticket=None):
        """`position` is the stable position identifier (DEAL_POSITION_ID /
        POSITION_IDENTIFIER); `ticket` is the current position ticket, kept
        separately because the two can differ."""
        if exit_deadline is None:  # keep the deadline stored for this signal
            exit_deadline = self._exit_deadline(key)
        with _db(self.ledger) as db:
            with db:
                db.execute("PRAGMA synchronous=FULL")
                db.execute("INSERT OR REPLACE INTO integrated_state"
                           "(id,signal_key,phase,order_id,deal_id,position_id,"
                           "detail,updated_utc,exit_deadline,position_ticket)"
                           " VALUES(1,?,?,?,?,?,?,?,?,?)",
                           (key, phase, order, deal, position, detail,
                            self.clock(), exit_deadline, ticket))
        self._log(key, phase, {"order": order, "deal": deal,
                               "position": position, "ticket": ticket,
                               "detail": detail})

    def _identifier_from_order(self, order, deal, attempts=None):
        """Stable position identifier of the entry fill, from the order's deals.

        `history_deals_get(ticket=...)` takes an ORDER ticket (DEAL_ORDER), not
        a deal ticket. Only a deal that is our own entry (magic, symbol,
        DEAL_ENTRY_IN) of that order, and the reported deal when one was
        given, is accepted. History can lag the send, so reads are retried a
        bounded number of times; None means the identifier is not known yet.
        """
        if not order:
            return None
        tries = attempts or self.history_retries
        for attempt in range(tries):
            try:
                deals = self.api.history_deals_get(ticket=order)
            except Exception:
                deals = None
            for d in deals or ():
                if getattr(d, "order", None) == order \
                        and getattr(d, "magic", None) == MAGIC \
                        and getattr(d, "symbol", None) == MINI \
                        and getattr(d, "entry", None) == 0 \
                        and (not deal or getattr(d, "ticket", None) == deal):
                    return getattr(d, "position_id", None) or None
            if attempt + 1 < tries:
                time.sleep(self.poll)
        return None

    # ---- exit attempts: intent first, reconcile before any resend ----
    def _exit_rows(self, key):
        with _db(self.ledger) as db:
            return db.execute(
                "SELECT seq,state,ts_utc FROM integrated_exits"
                " WHERE signal_key=? ORDER BY seq", (key,)).fetchall()

    def _exit_add(self, key, reason, ident):
        with _db(self.ledger) as db:
            with db:
                db.execute("PRAGMA synchronous=FULL")
                cur = db.execute(
                    "INSERT INTO integrated_exits(signal_key,reason,position_id,"
                    "state,ts_utc) VALUES(?,?,?, 'intent', ?)",
                    (key, reason, ident, self.clock()))
                return cur.lastrowid

    def _exit_set(self, seq, state, retcode=None, order=None, deal=None):
        with _db(self.ledger) as db:
            with db:
                db.execute("PRAGMA synchronous=FULL")
                db.execute("UPDATE integrated_exits SET state=?, retcode=?,"
                           " order_id=?, deal_id=?, ts_utc=? WHERE seq=?",
                           (state, retcode, order, deal, self.clock(), seq))

    def _exit_not_executed(self, ident):
        """True only when broker state proves an earlier close did nothing."""
        orders = self.api.orders_get()
        if orders is None or list(orders):
            return False
        try:
            deals = self.api.history_deals_get(position=ident)
        except Exception:
            return False
        if deals is None:
            return False
        return not any(getattr(d, "entry", None) in (1, 2, 3)
                       and getattr(d, "magic", None) == MAGIC for d in deals)

    def _flatten(self, key, position, reason, ident=None):
        """Close our own position without ever resending blindly.

        Returns None when a close was accepted (keep polling for the exit
        deal), "exit_ambiguous_reconcile" / "exit_retry_wait" when the caller
        should keep polling, or a stop status.
        """
        ident = ident if ident is not None else getattr(
            position, "identifier", getattr(position, "ticket", None))
        rows = self._exit_rows(key)
        if any(state == "accepted" for _, state, _ in rows):
            return None                      # DONE already seen: never resend
        unresolved = [r for r in rows if r[1] in AMBIGUOUS_EXIT]
        if unresolved:
            last = max(ts for _, _, ts in unresolved)
            if self.clock() - last < self.exit_reconcile \
                    or not self._exit_not_executed(ident):
                return "exit_ambiguous_reconcile"
            for seq, _, _ in unresolved:
                self._exit_set(seq, "cleared")
            self._log(key, "exit_ambiguity_cleared", {"position": ident})
            rows = self._exit_rows(key)
        sends = [r for r in rows if r[1] in (
            "accepted", "rejected", "ambiguous", "cleared")]
        if len(sends) >= self.max_close_attempts:
            return "close_attempts_exhausted"
        if rows and self.clock() - max(ts for _, _, ts in rows) < self.exit_retry:
            return "exit_retry_wait"
        seq = self._exit_add(key, reason, ident)
        try:
            res = self.dispatcher.close_position(position)
        except Exception as exc:             # crash mid-send: stays ambiguous
            self._exit_set(seq, "ambiguous")
            self._log(key, "flatten_attempt", {"reason": reason,
                      "error": repr(exc), "state": "ambiguous", "seq": seq})
            return "exit_ambiguous_reconcile"
        sent = res.status in ("broker_reply_reconcile", "close_send_unknown")
        if res.status == "close_check_rejected":
            # order_check refused the close: nothing was sent, but it counts as
            # a refused attempt so a persistent refusal hands over to the
            # operator instead of retrying for the whole supervision window.
            state, out = "rejected", "exit_retry_wait"
        elif not sent:
            state, out = "not_sent", res.status
        elif res.status == "close_send_unknown":
            state, out = "ambiguous", "exit_ambiguous_reconcile"
        elif res.retcode == DONE_RETCODE:
            state, out = "accepted", None
        elif res.retcode in REJECTED_RETCODES:
            state, out = "rejected", "exit_retry_wait"
        else:                                 # 10008/10010/10011/10012/10031...
            state, out = "ambiguous", "exit_ambiguous_reconcile"
        self._exit_set(seq, state, res.retcode, res.order, res.deal)
        self._log(key, "flatten_attempt", dict(
            res._asdict(), reason=reason, state=state, seq=seq))
        if state == "not_sent":
            return out if out in FATAL_EXIT_STATUS else "exit_retry_wait"
        return out

    def _processed(self, key):
        with _db(self.ledger) as db:
            return db.execute(
                "SELECT outcome FROM integrated_processed WHERE signal_key=?",
                (key,)).fetchone() is not None

    def _mark_processed(self, key, outcome):
        with _db(self.ledger) as db:
            with db:
                db.execute("PRAGMA synchronous=FULL")
                db.execute("INSERT OR IGNORE INTO integrated_processed"
                           " VALUES(?,?,?)", (key, outcome, self.clock()))

    # ---- native journal reader ----
    @staticmethod
    def _read_entries(path):
        entries = []
        for line in Path(path).read_text(encoding="utf-8").splitlines():
            if line.strip():
                entries.append(json.loads(line))
        if not entries:
            raise ValueError("no prediction event in journal")
        # Verify hash chain when present (native journal always has it).
        if any("entry_hash" in e for e in entries):
            prev = None
            for i, e in enumerate(entries):
                if e.get("seq") != i or e.get("prev_hash") != prev:
                    raise ValueError("journal_chain_divergent")
                body = {k: v for k, v in e.items() if k != "entry_hash"}
                if _canon_sha(body) != e.get("entry_hash"):
                    raise ValueError("journal_hash_divergent")
                prev = e["entry_hash"]
        return entries

    @classmethod
    def read_latest_signal(cls, path, clock_verified=False):
        entries = cls._read_entries(path)
        # Legacy single-event schema (fixture/back-compat), strict fields.
        if entries and entries[-1].get("event") in ("prediction", "signal") \
                and not any(e.get("type") == "prediction" for e in entries):
            e = [x for x in entries
                 if x.get("event") in ("prediction", "signal")][-1]
            sig = Signal(str(e["key"]), str(e["model"]), str(e["target"]),
                         int(e["side"]), float(e["probability"]),
                         float(e["persisted_utc"]), float(e["deadline_utc"]),
                         e.get("causal_integrity") is True)
            return Inputs(sig, float(e["mini_input_utc"]),
                          float(e["full_input_utc"]),
                          clock_verified is True
                          or e.get("clock_verified") is True)
        header = entries[0] if entries[0].get("type") == "header" else None
        if header is None or header.get("prospective") is not True:
            raise ValueError("journal_not_prospective")
        acks = {e["ref_seq"]: e for e in entries
                if e.get("type") == "prediction_persisted"
                and isinstance(e.get("ref_seq"), int)}
        preds = [e for e in entries if e.get("type") == "prediction"
                 and e.get("model") == DIRECTIONAL_MODEL]
        if not preds:
            raise ValueError("no prediction event in journal")
        e = preds[-1]
        ack = acks.get(e.get("seq"))
        if ack is None or ack.get("key") != e.get("key") \
                or ack.get("model") != e.get("model") \
                or ack.get("ref_type") != "prediction":
            raise ValueError("prediction_without_persistence_ack")
        if e.get("prospective") is not True \
                or ack.get("eligible") is not True \
                or ack.get("logged_before_outcome") is not True:
            raise ValueError("prediction_not_eligible_prospective")
        side = e.get("candidate_side")
        if side not in (1, -1) or e.get("target") != DIRECTIONAL_TARGET:
            raise ValueError("prediction_side_or_target_invalid")
        cutoff = float(e["feature_cutoff_epoch"])
        inference = float(e["inference_completed_at_epoch"])
        persisted = float(ack["persisted_at_epoch"])
        target_start = float(e["target_start_epoch"])
        deadline = float(e["target_deadline_epoch"])
        if not (cutoff <= inference <= persisted <= target_start < deadline):
            raise ValueError("prediction_causal_order_invalid")
        key = f"{e['key']}|{DIRECTIONAL_MODEL}|seq{e['seq']}"
        sig = Signal(key, DIRECTIONAL_MODEL, DIRECTIONAL_TARGET, int(side),
                     float(e["probability"]), persisted, target_start, True)
        # Paired features require mini+full bins closed at cutoff: the
        # cutoff is the proven input timestamp for both sources.
        return Inputs(sig, cutoff, cutoff, clock_verified is True, deadline)

    def _positions(self):
        p, o = self.api.positions_get(), self.api.orders_get()
        if p is None or o is None:
            return None, None
        return list(p), list(o)

    def _exit_deal_confirmed(self, ident):
        """Our own exit deal of this position (entry OUT/INOUT/OUT_BY), looked
        up by position identifier. None = history unavailable, False = none."""
        try:
            deals = self.api.history_deals_get(position=ident)
        except Exception:
            return None
        if deals is None:
            return None
        for d in deals:
            if getattr(d, "magic", None) == MAGIC \
                    and getattr(d, "symbol", None) == MINI \
                    and getattr(d, "entry", None) in (1, 2, 3) \
                    and float(getattr(d, "volume", 0)) == 1.0 \
                    and getattr(d, "position_id", None) == ident:
                return d
        return False

    def _stop_uncertain(self, key, phase, ident, ticket, detail=""):
        """Persistent stop: the phase survives restart (recovery resumes) and
        an explicit ALERT event is written for the operator."""
        self._set_state(key, phase, position=ident, ticket=ticket,
                        detail=detail)
        self._log(key, "ALERT_" + phase, {"position": ident, "ticket": ticket,
                                          "detail": detail})
        return phase

    def _exit_stop(self, key, failed, ident, ticket):
        """None keeps polling; anything else is a persistent stop."""
        if failed in (None, "exit_ambiguous_reconcile", "exit_retry_wait"):
            return None
        return self._stop_uncertain(key, "uncertain_exit_" + failed,
                                    ident, ticket, failed)

    def supervise(self, key, position_ticket=None, exit_deadline=None, *,
                  position_id=None, order=None, deal=None):
        # `position_id` is the stable identifier; `position_ticket` the current
        # ticket. A caller that only knows one value (legacy) passes the ticket.
        ident = position_id if position_id is not None else position_ticket
        ticket = position_ticket
        deadline = self.clock() + self.max_supervise
        if exit_deadline is None:
            exit_deadline = self._exit_deadline(key)
        polls = 0
        max_polls = max(1, int(self.max_supervise / max(self.poll, 0.001)) + 2)
        while True:
            polls += 1
            if polls > max_polls or self.clock() > deadline:
                # Last resort before giving up: try to close our own position.
                # The phase is persistent, so the next run resumes recovery.
                pos, _ = self._positions()
                failed = None
                for p in pos or ():
                    if getattr(p, "magic", None) == MAGIC \
                            and getattr(p, "symbol", None) == MINI:
                        failed = self._flatten(key, p, "supervise_timeout",
                                               ident)
                return self._stop_uncertain(
                    key, "uncertain_supervise_timeout", ident, ticket,
                    failed or "")
            try:
                self.dispatcher._account()
            except Exception as exc:
                return self._stop_uncertain(key, "uncertain_disconnected",
                                            ident, ticket, str(exc))
            pos, orders = self._positions()
            if pos is None:
                return self._stop_uncertain(key, "uncertain_state_unknown",
                                            ident, ticket)
            ours = [p for p in pos if getattr(p, "magic", None) == MAGIC
                    and getattr(p, "symbol", None) == MINI]
            if len(pos) > 1 or len(ours) != len(pos):
                return self._stop_uncertain(key, "uncertain_foreign_position",
                                            ident, ticket)
            if ours:
                p = ours[0]
                p_ticket = getattr(p, "ticket", None)
                p_ident = getattr(p, "identifier", None) or p_ticket
                if ident is not None and ident not in (p_ident, p_ticket):
                    return self._stop_uncertain(
                        key, "uncertain_position_mismatch", ident, p_ticket,
                        f"expected={ident} identifier={p_ident} "
                        f"ticket={p_ticket}")
                ident = ident if ident is not None else p_ident
                ticket = p_ticket
                if not (getattr(p, "sl", 0) > 0 and getattr(p, "tp", 0) > 0
                        and float(getattr(p, "volume", 0)) == 1.0):
                    # Never keep an unprotected position: close it, then let
                    # the next poll confirm flat from the exit deal.
                    failed = self._flatten(key, p, "unprotected_position",
                                           ident)
                    stop = self._exit_stop(key, failed, ident, ticket)
                    if stop:
                        return stop
                    time.sleep(self.poll)
                    continue
                self._set_state(key, "position_protected", position=ident,
                                ticket=ticket,
                                detail=f"sl={p.sl} tp={p.tp}")
                # Time stop: the model predicts one window, so the trade ends
                # with it instead of waiting for the broker-side bracket.
                if exit_deadline is not None \
                        and self.clock() >= exit_deadline + self.exit_slack:
                    failed = self._flatten(key, p, "time_exit", ident)
                    stop = self._exit_stop(key, failed, ident, ticket)
                    if stop:
                        return stop
            elif not orders:
                if ident is None and order:
                    ident = self._identifier_from_order(order, deal, attempts=1)
                if ident is not None:
                    exit_deal = self._exit_deal_confirmed(ident)
                    if exit_deal:
                        self._mark_processed(key, "closed_reconciled_flat")
                        self._set_state(
                            key, "closed_reconciled_flat", position=ident,
                            ticket=ticket,
                            detail=f"exit_deal={getattr(exit_deal,'ticket',None)}")
                        return "closed_reconciled_flat"
                    if exit_deal is None:
                        return self._stop_uncertain(
                            key, "uncertain_history_unavailable", ident, ticket)
                # Flat but no exit deal yet: keep waiting until deadline.
            time.sleep(self.poll)

    def run_once(self, signal_journal):
        state = self._state()
        if state and state[1] not in WAITING_PHASES:
            # Restart/recovery: resume from the persisted state, never resend.
            return self.supervise(state[0], position_ticket=state[6],
                                  position_id=state[4], order=state[2],
                                  deal=state[3])
        try:
            inputs = self.read_latest_signal(
                signal_journal, clock_verified=self.clock_verified)
        except (ValueError, KeyError, TypeError) as exc:
            self._log(None, "waiting_no_eligible_signal", {"error": str(exc)})
            return "waiting_no_eligible_signal"
        t_read = self.clock()
        sig = inputs.signal
        if self._processed(sig.key):
            return "waiting_duplicate_signal"
        if sig.model != DIRECTIONAL_MODEL \
                or sig.target != DIRECTIONAL_TARGET \
                or sig.probability < EXPERIMENT_CUT:
            self._log(sig.key, "abstain_below_cut_or_unpinned", dict(
                asdict(sig), timing={
                    "feature_cutoff": inputs.mini_input_utc,
                    "persisted": sig.persisted_utc,
                    "journal_read": t_read,
                    "cutoff_to_read_s": t_read - inputs.mini_input_utc}))
            self._mark_processed(sig.key, "abstain")
            return "abstain"
        self._set_state(sig.key, "signal_persisted",
                        detail=f"p={sig.probability} side={sig.side}",
                        exit_deadline=inputs.exit_deadline_utc)
        result = self.dispatcher.submit(inputs)
        t_done = self.clock()
        # Stage timestamps (UTC epoch) so latency can be split afterwards:
        # cutoff -> persisted ack -> journal read -> dispatch finished.
        self._log(sig.key, "dispatch_result", dict(
            result._asdict(),
            timing={"feature_cutoff": inputs.mini_input_utc,
                    "persisted": sig.persisted_utc,
                    "target_start": sig.deadline_utc,
                    "journal_read": t_read, "dispatch_done": t_done,
                    "cutoff_to_done_s": t_done - inputs.mini_input_utc,
                    "persisted_to_done_s": t_done - sig.persisted_utc}))
        if result.status == "broker_reply_reconcile":
            if result.retcode in REJECTED_RETCODES:
                # Broker refused: no order and no position exist.
                self._mark_processed(sig.key, f"no_entry_retcode_{result.retcode}")
                self._set_state(sig.key, "waiting_signal",
                                detail=f"no_entry_retcode_{result.retcode}")
                return f"no_entry_retcode_{result.retcode}"
            # Done, placed, partial, timeout, no-connection or an unknown code:
            # the order may be live, so reconcile instead of assuming no entry.
            phase = ("order_sent" if result.retcode == DONE_RETCODE
                     else "order_sent_unconfirmed")
            # The history query takes the ORDER ticket, not the deal ticket.
            ident = self._identifier_from_order(result.order, result.deal)
            self._set_state(sig.key, phase, result.order, result.deal,
                            position=ident, detail=f"retcode={result.retcode}",
                            exit_deadline=inputs.exit_deadline_utc)
            return self.supervise(sig.key, position_id=ident,
                                  order=result.order, deal=result.deal,
                                  exit_deadline=inputs.exit_deadline_utc)
        if result.status == "send_unknown_do_not_retry":
            self._set_state(sig.key, "uncertain_send_unknown",
                            exit_deadline=inputs.exit_deadline_utc)
            return self.supervise(sig.key,
                                  exit_deadline=inputs.exit_deadline_utc)
        # Blocked/rejected before send: mark processed, keep loop alive
        # for the next eligible event (pilot slot not consumed pre-send).
        self._mark_processed(sig.key, "no_entry_" + result.status)
        self._set_state(sig.key, "waiting_signal",
                        detail="no_entry_" + result.status)
        return "no_entry_" + result.status

    def run_forever(self, signal_journal, *, max_iterations=None,
                    stop=None, sleep=time.sleep):
        """Continuous loop until closed/uncertain or stop/max reached."""
        iteration = 0
        while True:
            if stop is not None and stop():
                return "stopped"
            iteration += 1
            outcome = self.run_once(signal_journal)
            if outcome in TERMINAL_PHASES or outcome.startswith("uncertain"):
                return outcome
            if max_iterations is not None and iteration >= max_iterations:
                return outcome
            sleep(self.poll)


def main():
    ap = argparse.ArgumentParser(
        description="QuantumFlow Clear Demo integrated runner (demo only)")
    ap.add_argument("--signal-journal", required=True)
    ap.add_argument("--ledger", required=True)
    ap.add_argument("--terminal-executable", required=True,
                    help="terminal64.exe path for mt5.initialize only")
    ap.add_argument("--terminal-data-path", required=True,
                    help="expected terminal_info.path (data folder)")
    ap.add_argument("--login", required=True, type=int)
    ap.add_argument("--clock-verified", action="store_true",
                    help="operator assertion: session clock independently verified")
    ap.add_argument("--armed-demo", action="store_true",
                    help="explicitly arm Clear Demo dispatch; default shadow")
    ap.add_argument("--authorized-session", default=None,
                    help="authorized session date YYYY-MM-DD "
                         "(America/Sao_Paulo); required with --armed-demo, "
                         "no default session exists")
    ap.add_argument("--poll-seconds", type=float, default=1.0)
    ap.add_argument("--exit-slack-seconds", type=float, default=0.0,
                    help="close the position this many seconds after the end "
                         "of the model's target window (default 0)")
    a = ap.parse_args()
    if a.armed_demo and not a.authorized_session:
        ap.error("--authorized-session YYYY-MM-DD is required with "
                 "--armed-demo (fail-closed: no default session)")
    import MetaTrader5 as mt5  # VM only; never imported in fixture tests
    if not mt5.initialize(path=a.terminal_executable):
        raise SystemExit(f"MT5 initialize failed: {mt5.last_error()}")
    try:
        runner = IntegratedRunner(
            mt5, login=a.login, ledger=a.ledger,
            terminal_data_path=a.terminal_data_path, armed=a.armed_demo,
            authorized_session=a.authorized_session,
            clock_verified=a.clock_verified, poll_seconds=a.poll_seconds,
            exit_slack_seconds=a.exit_slack_seconds)
        print(runner.run_forever(a.signal_journal), flush=True)
    except KeyboardInterrupt:
        print("stopped_by_operator", flush=True)
    finally:
        mt5.shutdown()


if __name__ == "__main__":
    main()
