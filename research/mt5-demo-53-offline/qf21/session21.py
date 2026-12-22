"""Dedicated 21 Dec Clear Demo session. CLI can only collect and observe."""
import argparse
import json
import time
from datetime import datetime, timezone
from pathlib import Path, PureWindowsPath
from demo_dispatch import MINI, FULL, SERVER, CLOCK_SHIFT
from gate import DIRECTIONAL_MODEL as PAIR, DIRECTIONAL_TARGET
from qf_mt5_calibration_shadow import (Mt5ShadowRunner, load_pinned_model,
    model_target, _load_models_manifest, session_window)
from qf_feed_supervisor import GlobalHealth
from qf_producer_feed_gate import CoverageSnapshot, install_feed_gate

DAY = "2026-12-21"
WINDOW = session_window(DAY)
START, END = WINDOW["start_epoch_raw"], WINDOW["end_epoch_raw"]
BIN_SECONDS = 10
POLL_SECONDS = .1


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def model_file(path, expected):
    m, pin = _load_models_manifest(path)[PAIR]
    require(pin == expected, "external_pin_mismatch")
    load_pinned_model(m, expected)
    require(m.get("arm") == PAIR and m["asset"] == "WDO"
            and model_target(m) == DIRECTIONAL_TARGET, "wrong_model")
    return {PAIR: (m, pin)}


def verify(api, login, terminal):
    a, t = api.account_info(), api.terminal_info()
    # Keep every guard independent so a transient failure names the exact
    # condition instead of collapsing unrelated states into demo_identity.
    require(a is not None, "demo_account_info_unavailable")
    require(t is not None, "demo_terminal_info_unavailable")
    require(t.connected is True, "demo_terminal_disconnected")
    require(login > 0 and a.login == login, "demo_login_changed")
    require(a.server == SERVER, "demo_server_changed")
    require(type(a.trade_mode) is int, "demo_trade_mode_invalid")
    require(a.trade_mode == 0, "demo_account_not_demo")
    require(a.currency == "BRL", "demo_currency_changed")
    require(PureWindowsPath(terminal).is_absolute(), "terminal_path_not_absolute")
    require(PureWindowsPath(t.path) == PureWindowsPath(terminal),
            "demo_terminal_path_changed")


class Reader:
    """Only the methods needed by Mt5ShadowRunner. No implicit reconnect."""
    def __init__(self, api, login, terminal, stream, clock, *,
                 attempts=3, retry_sleep=time.sleep):
        require(type(attempts) is int and 1 <= attempts <= 5,
                "invalid_copy_attempts")
        self.account_info = api.account_info
        self.terminal_info = api.terminal_info
        self.COPY_TICKS_ALL = api.COPY_TICKS_ALL
        self.api, self.login, self.terminal = api, login, terminal
        self.fetch = api.copy_ticks_range
        self.last_error = getattr(
            api, "last_error", lambda: (None, "last_error_unavailable"))
        self.stream, self.clock = stream, clock
        self.attempts, self.retry_sleep = attempts, retry_sleep
        self.check()

    def check(self):
        transient = {"demo_account_info_unavailable",
                     "demo_terminal_info_unavailable",
                     "demo_terminal_disconnected"}
        for attempt in range(1, self.attempts + 1):
            try:
                verify(self.api, self.login, self.terminal)
                return
            except ValueError as exc:
                reason = str(exc)
                if reason not in transient or attempt == self.attempts:
                    raise
                self._write(dict(kind="identity_diagnostic",
                    stage="identity_retry_" + str(attempt),
                    received=self.clock(), reason=reason, outcome="retry"))
                self.retry_sleep(.1 * attempt)

    @staticmethod
    def _utc(value):
        """MetaTrader5 requires UTC datetimes for CopyTicksRange.

        The shadow runner works in raw epoch seconds.  Passing those integers
        through happened to work for some recent WDO ranges but failed with
        ``Terminal: Call failed`` for the opening range and for DOL.  Convert
        explicitly at this boundary so producer and witness use the same SDK
        contract.
        """
        if isinstance(value, datetime):
            require(value.tzinfo is not None, "naive_copy_time")
            return value.astimezone(timezone.utc)
        require(type(value) in (int, float), "invalid_copy_time")
        return datetime.fromtimestamp(value, timezone.utc)

    @staticmethod
    def _error(value):
        if isinstance(value, tuple):
            return list(value)
        if isinstance(value, list):
            return value
        return [None, str(value)]

    def _write(self, payload):
        self.stream.write(json.dumps(payload, allow_nan=False) + "\n")
        self.stream.flush()

    def copy_ticks_range(self, symbol, start, end, flags):
        self.check()
        require(symbol in (MINI, FULL), "wrong_symbol")
        utc_start, utc_end = self._utc(start), self._utc(end)
        require(utc_start <= utc_end, "invalid_copy_window")
        last = None
        for attempt in range(1, self.attempts + 1):
            stage = "copy_ticks_range_attempt_" + str(attempt)
            raw = self.fetch(symbol, utc_start, utc_end, flags)
            receipt = self.clock()
            try:
                last = self._error(self.last_error())
            except Exception as exc:
                last = [None, "last_error_unavailable:" + type(exc).__name__]
            self.check()
            if raw is not None:
                rows = Mt5ShadowRunner._rows(raw)
                self._write(dict(kind="range", stage=stage, symbol=symbol,
                    start=start, end=end, start_utc=utc_start.isoformat(),
                    end_utc=utc_end.isoformat(), received=receipt,
                    attempt=attempt, last_error=last, rows=rows))
                return rows
            self._write(dict(kind="copy_diagnostic", stage=stage,
                symbol=symbol, start=start, end=end,
                start_utc=utc_start.isoformat(), end_utc=utc_end.isoformat(),
                received=receipt, attempt=attempt, last_error=last,
                outcome="retry" if attempt < self.attempts else "abstain"))
            if attempt < self.attempts:
                self.retry_sleep(.15 * attempt)
        # Never translate an SDK failure to an empty market interval.
        raise ValueError("copy_failed:%s:%s:%s:%s" %
                         (symbol, start, end, json.dumps(last)))


def unproven(cutoff, now):
    # MT5 range responses alone do not certify completeness.
    return CoverageSnapshot(GlobalHealth())


def connect_gate(producer, snapshot):
    require(callable(snapshot), "coverage_source_required")
    return install_feed_gate(producer, model_dependencies={PAIR:(MINI, FULL)},
                             snapshot=snapshot)


def bootstrap_from(now, start):
    """Return at most the latest closed bin when joining a live session.

    A late observer must not assume that its terminal can serve the opening
    history.  Start from one recently closed interval and earn all additional
    history prospectively.  Downstream feature and coverage gates remain
    responsible for abstaining until their full warmup is proven.
    """
    require(type(now) in (int, float) and type(start) in (int, float),
            "invalid_bootstrap_clock")
    if now < start + BIN_SECONDS:
        return start
    closed_end = (int(now) // BIN_SECONDS) * BIN_SECONDS
    return max(start, closed_end - BIN_SECONDS)


def reserve(root, session_date=DAY):
    path = Path(root) / ("QF-" + session_date)
    path.mkdir(exist_ok=False)
    return path


def observe(api, models, root, login, terminal, clock=time.time,
            sleep=time.sleep, *, snapshot_factory=None, session_date=DAY):
    window = session_window(session_date)
    start, end = window["start_epoch_raw"], window["end_epoch_raw"]
    now = clock()
    require(start - 2700 <= now < end, "outside_preflight_or_session")
    verify(api, login, terminal)
    for symbol in (MINI, FULL):
        info = api.symbol_info(symbol)
        require(info and info.visible, "symbol_not_visible_" + symbol)
    require(callable(snapshot_factory), "coverage_factory_required")
    path = reserve(root, session_date)
    with (path / "ranges.jsonl").open("x", encoding="utf8") as stream:
        reader = Reader(api, login, terminal, stream, clock)
        producer = Mt5ShadowRunner(reader, models, mini=MINI, full=FULL,
            session_date=session_date, shift_seconds=CLOCK_SHIFT, hypothesis="Clear-10800",
            prospective=True, poll_interval_s=POLL_SECONDS, clock=clock,
            journal_path=str(path / "shadow.jsonl"))
        try:
            connect_gate(producer, snapshot_factory(producer))
            print("CLEAR_DEMO_OBSERVATION_ONLY", session_date, flush=True)
            previous = bootstrap_from(now, start)
            stream.write(json.dumps(dict(kind="bootstrap", now=now,
                session_start=start, from_epoch=previous,
                policy="latest_closed_bin_then_prospective_warmup")) + "\n")
            stream.flush()
            first_poll = True
            while True:
                now = clock()
                if now >= end:
                    break
                require(now >= start - 2700, "clock_regression")
                if now < start:
                    sleep(min(2, start-now))
                    continue
                require(now >= previous, "clock_regression")
                # The first request is exactly one recent closed interval.
                # Later polls retain the established two-second overlap used
                # for SDK boundary/deduplication handling.
                from_epoch = previous if first_poll else max(start, previous-2)
                # Preserve sub-second boundaries.  Truncating `now` before
                # CopyTicksRange can make the producer compare a different
                # effective range from the witness near a cutoff.
                producer.poll(from_epoch=from_epoch-CLOCK_SHIFT,
                              to_epoch=now-CLOCK_SHIFT)
                first_poll = False
                previous = now
                sleep(POLL_SECONDS)
        finally:
            producer.journal.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    for arg in ("models", "pin", "root", "terminal"):
        parser.add_argument("--"+arg, required=True)
    parser.add_argument("--login", type=int, required=True)
    parser.add_argument("--session-date", required=True)
    parser.add_argument("--witness-root", type=Path, required=True)
    parser.add_argument("--witness-secret-file", type=Path, required=True)
    parser.add_argument("--witness-segment", type=int, default=1)
    args = parser.parse_args()
    models = model_file(args.models, args.pin)
    import MetaTrader5 as api
    require(api.initialize(path=str(Path(args.terminal)/"terminal64.exe")), "mt5_init")
    try:
        from evidence21 import Evidence
        from witness21 import StoreProvider
        secret = args.witness_secret_file.read_bytes()
        require(len(secret) >= 32, "weak_witness_secret")
        def factory(runner):
            provider = StoreProvider(args.witness_root, secret,
                                     segment=args.witness_segment,
                                     session_date=args.session_date)
            def checks():
                verify(api, args.login, args.terminal)
                return GlobalHealth()
            return Evidence(runner, provider, checks,
                            "authenticated_separate_mt5_terminal")
        observe(api, models, args.root, args.login, args.terminal,
                snapshot_factory=factory, session_date=args.session_date)
    finally:
        api.shutdown()
