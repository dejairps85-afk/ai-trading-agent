"""Dedicated 21 Dec Clear Demo session. CLI can only collect and observe."""
import argparse
import json
import time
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
    require(a and t and t.connected and a.login == login and login > 0
            and a.server == SERVER and type(a.trade_mode) is int
            and a.trade_mode == 0 and a.currency == "BRL"
            and PureWindowsPath(terminal).is_absolute()
            and PureWindowsPath(t.path) == PureWindowsPath(terminal), "demo_identity")


class Reader:
    """Only the methods needed by Mt5ShadowRunner. No implicit reconnect."""
    def __init__(self, api, login, terminal, stream, clock):
        self.account_info = api.account_info
        self.terminal_info = api.terminal_info
        self.COPY_TICKS_ALL = api.COPY_TICKS_ALL
        self.check = lambda: verify(api, login, terminal)
        self.fetch = api.copy_ticks_range
        self.stream, self.clock = stream, clock
        self.check()

    def copy_ticks_range(self, symbol, start, end, flags):
        self.check()
        require(symbol in (MINI, FULL), "wrong_symbol")
        raw = self.fetch(symbol, start, end, flags)
        receipt = self.clock()
        self.check()
        require(raw is not None, "copy_failed")
        rows = Mt5ShadowRunner._rows(raw)
        self.stream.write(json.dumps(dict(symbol=symbol, start=start, end=end,
            received=receipt, rows=rows), allow_nan=False) + "\n")
        self.stream.flush()
        return rows


def unproven(cutoff, now):
    # MT5 range responses alone do not certify completeness.
    return CoverageSnapshot(GlobalHealth())


def connect_gate(producer, snapshot=unproven):
    return install_feed_gate(producer, model_dependencies={PAIR:(MINI, FULL)},
                             snapshot=snapshot)


def reserve(root):
    path = Path(root) / ("QF-" + DAY)
    path.mkdir(exist_ok=False)
    return path


def observe(api, models, root, login, terminal, clock=time.time, sleep=time.sleep):
    now = clock()
    require(START - 2700 <= now < END, "outside_preflight_or_session")
    verify(api, login, terminal)
    for symbol in (MINI, FULL):
        info = api.symbol_info(symbol)
        require(info and info.visible, "symbol_not_visible_" + symbol)
    path = reserve(root)
    with (path / "ranges.jsonl").open("x", encoding="utf8") as stream:
        reader = Reader(api, login, terminal, stream, clock)
        producer = Mt5ShadowRunner(reader, models, mini=MINI, full=FULL,
            session_date=DAY, shift_seconds=CLOCK_SHIFT, hypothesis="Clear-10800",
            prospective=True, poll_interval_s=.4, clock=clock,
            journal_path=str(path / "shadow.jsonl"))
        try:
            connect_gate(producer)
            print("CLEAR_DEMO_OBSERVATION_ONLY", DAY, flush=True)
            previous = max(START, now - 900)
            while True:
                now = clock()
                if now >= END:
                    break
                require(now >= START - 2700, "clock_regression")
                if now < START:
                    sleep(min(2, START-now))
                    continue
                require(now >= previous, "clock_regression")
                producer.poll(from_epoch=int(max(START, previous-2))-CLOCK_SHIFT,
                              to_epoch=int(now)-CLOCK_SHIFT)
                previous = now
                sleep(.4)
        finally:
            producer.journal.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    for arg in ("models", "pin", "root", "terminal"):
        parser.add_argument("--"+arg, required=True)
    parser.add_argument("--login", type=int, required=True)
    args = parser.parse_args()
    models = model_file(args.models, args.pin)
    import MetaTrader5 as api
    require(api.initialize(path=str(Path(args.terminal)/"terminal64.exe")), "mt5_init")
    try:
        observe(api, models, args.root, args.login, args.terminal)
    finally:
        api.shutdown()
