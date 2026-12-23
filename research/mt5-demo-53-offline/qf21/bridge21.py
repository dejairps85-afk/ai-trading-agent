"""In-process pilot boundary. No CLI or polling of arbitrary signal files."""
from session21 import (DAY, MINI, FULL, PAIR, START, END, CLOCK_SHIFT,
                       DIRECTIONAL_TARGET, verify, require, connect_gate)
from qf_demo_integrated import IntegratedRunner, WAITING_PHASES


class Pilot(IntegratedRunner):
    def __init__(self, api, producer, *, login, terminal, ledger, pin,
                 snapshot, independently_ready, clock, armed=False):
        require(producer.allow_fixture is False, "fixture_prohibited")
        require(producer.session_date == DAY and producer.prospective is True
                and producer.mini == MINI and producer.full == FULL
                and producer.shift_seconds == CLOCK_SHIFT
                and set(producer.models) == {PAIR}
                and producer.models[PAIR][1] == pin, "producer_binding")
        verify(api, login, terminal)
        self.producer, self.pin = producer, pin
        self.ready = independently_ready
        self.verify_demo = lambda: verify(api, login, terminal)
        connect_gate(producer, snapshot)
        self.cursor = producer.journal.count
        super().__init__(api, login=login, terminal_data_path=terminal,
                         ledger=ledger, authorized_session=DAY, clock=clock,
                         armed=armed, clock_verified=False, poll_seconds=.1)

    def read_latest_signal(self, path, clock_verified=False):
        # Use the same immutable snapshot for validation and dispatch.
        rows = self._read_entries(path)
        require(len(rows) == self.producer.journal.count
                and rows[-1].get("entry_hash") == self.producer.journal.last_hash,
                "journal_mismatch")
        h = rows[0]
        require(h["session_date"] == DAY and h["mini"] == MINI and h["full"] == FULL
                and h["model_pins"] == {PAIR:self.pin} and h["shift_seconds"] == CLOCK_SHIFT
                and h["account_mode"] == "demo", "header_binding")
        events = [r for r in rows[self.cursor:] if r["type"] in ("prediction","abstention")]
        self.cursor = len(rows)
        require(events and events[-1]["type"] == "prediction", "no_new_prediction")
        p = events[-1]
        require(p["session"] == DAY and p["model"] == p["arm"] == PAIR
                and p["target"] == DIRECTIONAL_TARGET and p["model_pin"] == self.pin
                and p["asset"] == "WDO" and p["source"] == "MT5"
                and p["contract"] == p["mini"] == MINI and p["full"] == FULL
                and p["quality"]["feed_gate"][PAIR]["allowed"] is True
                and type(p["candidate_side"]) is int
                and type(p["probability"]) in (int,float) and 0 <= p["probability"] <= 1,
                "unverified_paired_signal")
        cutoff = p["feature_cutoff_epoch"]
        require(START <= cutoff <= self.clock() < END and p["horizon_s"] == 10
                and p["target_start_epoch"] == cutoff+1
                and p["target_deadline_epoch"] == cutoff+12
                and p["key"] == f"{DAY}|{p['bin']}"
                and cutoff == self.producer._session_epoch(p["bin"]+10),
                "window_mismatch")
        self.verify_demo()
        require(self.ready() is True, "clock_calendar_or_session_unverified")
        class Frozen(IntegratedRunner):
            @staticmethod
            def _read_entries(_):
                return rows
        return Frozen.read_latest_signal(path, clock_verified=True)

    def after_poll(self):
        state = self._state()
        if state and state[1] not in WAITING_PHASES:
            return self.run_once(self.producer.journal.path)
        recent = self.producer.journal.read_from(self.cursor)
        if not any(r["type"] in ("prediction","abstention") for r in recent):
            self.cursor = self.producer.journal.count
            return "no_new_bin"
        return self.run_once(self.producer.journal.path)
