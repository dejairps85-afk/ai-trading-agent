"""Interactive Windows scheduled entrypoint. No dispatch imports or order methods."""
from pathlib import Path
import argparse
import hashlib
import json
import sys
import time

HERE = Path(__file__).resolve().parent
sys.path.extend([str(HERE.parent), str(HERE.parents[2]/"scripts")])
from session21 import (PAIR, MINI, FULL, SERVER, START, END, CLOCK_SHIFT,
                       verify, observe, require, load_pinned_model, model_target,
                       DIRECTIONAL_TARGET)

FILE_SHA = "8b5898289e801fc496a255846065af4260b33b94598d3107f4ab22364274092e"
PIN = "79b339410948d8860e9acd212eb437c143ca724c9e4207717cee21f78c8f9e3a"


def pinned(path):
    data = Path(path).read_bytes()
    require(hashlib.sha256(data).hexdigest() == FILE_SHA, "file_hash")
    m = load_pinned_model(json.loads(data), PIN)
    require(m["arm"] == PAIR and m["asset"] == "WDO"
            and model_target(m) == DIRECTIONAL_TARGET, "wrong_target")
    return {PAIR:(m,PIN)}


def binding(a):
    return hashlib.sha256(f"{a.login}|{a.server}|{a.trade_mode}".encode()).hexdigest()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("mode",choices=["preflight","observe"])
    parser.add_argument("model",type=Path)
    parser.add_argument("root",type=Path)
    parser.add_argument("terminal",type=Path)
    args = parser.parse_args()
    report = args.root/(args.mode+".jsonl")
    def log(event):
        with report.open("a", encoding="utf8") as out:
            print(json.dumps(dict(utc=time.time(),event=event)),file=out)
    log("starting")
    try:
        models = pinned(args.model)
        log("pin_ok")
        import MetaTrader5 as api
        require(api.initialize(path=str(args.terminal/"terminal64.exe"), timeout=15000),
                "terminal_init")
        try:
            a = api.account_info()
            require(a and a.server == SERVER and a.trade_mode == 0, "demo_only")
            verify(api,a.login,args.terminal)
            require(all(api.symbol_info(s) and api.symbol_info(s).visible
                        for s in (MINI,FULL)), "visibility")
            positions, orders = api.positions_get(), api.orders_get()
            require(positions is not None and orders is not None and
                    not positions and not orders, "not_flat")
            identity = args.root/"demo.sha256"
            if args.mode == "preflight" and not identity.exists():
                with identity.open("x") as out:
                    out.write(binding(a))
            require(identity.read_text() == binding(a), "demo_changed")
            log("demo_flat_symbols_verified")
            if args.mode == "observe":
                require(START-2700 <= time.time() < END,"date")
                while time.time() < START:
                    time.sleep(.5)
                # Feed label is a hypothesis, never a coverage proof.
                limit = min(time.time()+120,END)
                while time.time() < limit:
                    verify(api,a.login,args.terminal)
                    quotes = [api.symbol_info_tick(s) for s in (MINI,FULL)]
                    now = time.time()
                    if all(q and 0 <= now-q.time_msc/1000-CLOCK_SHIFT <= 2 for q in quotes):
                        break
                    time.sleep(.25)
                else:
                    raise ValueError("feed_clock_or_freshness")
                log("starting_observation_no_dispatch")
                observe(api,models,args.root,a.login,args.terminal)
        finally:
            api.shutdown()
        log("complete")
    except Exception as exc:
        log(type(exc).__name__ + (":"+str(exc) if isinstance(exc,ValueError) else ""))
        raise


if __name__ == "__main__":
    main()
