"""Authenticated coverage witness for the QF21 paired producer.

This process is deliberately separate from the producer.  It must be started
with a second MT5 terminal/data directory connected to the same Clear Demo
account.  It has no order imports or order methods.  A closed 10-second range
is published only when two independent reads are byte-for-byte stable and the
terminal reports no error.  The consumer still compares every published trade
with the producer buffer before granting a coverage proof.
"""
from __future__ import annotations

import argparse
import hashlib
import hmac
import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path, PureWindowsPath

from session21 import DAY, MINI, FULL, START, END, CLOCK_SHIFT, require, verify
from qf_mt5_calibration_shadow import Mt5ShadowRunner

TRADE_FLAGS = 8 | 16 | 32 | 64
FORMAT = "qf21-mt5-witness-v1"


def _canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False).encode("utf-8")


def _sign(body, secret):
    return hmac.new(secret, _canonical(body), hashlib.sha256).hexdigest()


def _trade_keys(raw):
    rows = Mt5ShadowRunner._rows(raw)
    return [list(Mt5ShadowRunner._key(row)) for row in rows
            if int(row.get("flags", 0)) & TRADE_FLAGS]


def stable_interval(api, symbol, start_msc, end_msc, *, receipt_msc,
                    segment, first_seq, secret, session_date=DAY,
                    pause=lambda: None, max_reads=3):
    """Build one signed half-open interval or fail closed.

    MT5 CopyTicksRange is inclusive at both ends.  The upper bound is therefore
    end-1ms so adjacent witness intervals cannot share a tick.
    """
    require(symbol in (MINI, FULL) and type(start_msc) is int
            and type(end_msc) is int and start_msc < end_msc,
            "witness_interval")
    raw_start = start_msc - CLOCK_SHIFT * 1000
    raw_end = end_msc - CLOCK_SHIFT * 1000 - 1
    start = datetime.fromtimestamp(raw_start / 1000, timezone.utc)
    end = datetime.fromtimestamp(raw_end / 1000, timezone.utc)
    require(type(max_reads) is int and 2 <= max_reads <= 5,
            "witness_max_reads")
    prior = None
    stable = None
    for attempt in range(max_reads):
        raw = api.copy_ticks_range(symbol, start, end, api.COPY_TICKS_ALL)
        err = api.last_error()
        require(raw is not None and err[0] in (0, 1), "witness_copy_failed")
        current = _trade_keys(raw)
        if prior is not None and current == prior:
            stable = current
            break
        prior = current
        if attempt + 1 < max_reads:
            pause()
    # A third read may confirm a settling second read.  No convergence still
    # fails closed; no data are published or silently reconciled.
    require(stable is not None, "witness_range_unstable")
    a = stable
    last_seq = first_seq + len(a) - 1
    receipt = receipt_msc() if callable(receipt_msc) else receipt_msc
    require(type(receipt) is int and receipt >= end_msc,
            "witness_receipt_before_interval")
    body = {
        "format": FORMAT, "session": session_date, "symbol": symbol,
        "start": start_msc, "end": end_msc, "received": receipt,
        "segment": segment, "first_seq": first_seq,
        "last_seq": last_seq, "trades": a,
        "source": "separate_mt5_terminal_stable_copyticksrange",
    }
    return dict(body, hmac_sha256=_sign(body, secret))


def publish(path, payload):
    """Create exactly once; an existing interval is never overwritten."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    data = _canonical(payload) + b"\n"
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        os.write(fd, data)
        os.fsync(fd)
    finally:
        os.close(fd)


class StoreProvider:
    """Authenticated read side used by :class:`evidence21.Evidence`."""
    def __init__(self, root, secret, *, segment=1, session_date=DAY):
        self.root = Path(root)
        self.secret = secret
        self.segment = segment
        self.session_date = session_date

    def _path(self, symbol, end_msc):
        return self.root / self.session_date / symbol / (str(end_msc) + ".json")

    def __call__(self, symbol, start_msc, end_msc):
        from evidence21 import Interval
        payload = json.loads(self._path(symbol, end_msc).read_text("utf-8"))
        signature = payload.pop("hmac_sha256", None)
        require(hmac.compare_digest(signature or "", _sign(payload, self.secret)),
                "witness_signature")
        require(payload.get("format") == FORMAT
                and payload.get("session") == self.session_date
                and payload.get("symbol") == symbol
                and payload.get("start") == start_msc
                and payload.get("end") == end_msc
                and payload.get("segment") == self.segment,
                "witness_binding")
        trades = tuple((payload["first_seq"] + i, tuple(values))
                       for i, values in enumerate(payload["trades"]))
        expected_last = payload["first_seq"] + len(trades) - 1
        require(payload["last_seq"] == expected_last, "witness_sequence")
        return Interval(payload["session"], symbol, start_msc, end_msc,
                        payload["received"], payload["segment"],
                        payload["first_seq"], payload["last_seq"], trades)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--terminal", type=Path, required=True)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--secret-file", type=Path, required=True)
    parser.add_argument("--login", type=int, required=True)
    parser.add_argument("--session-date", required=True)
    args = parser.parse_args()
    secret = args.secret_file.read_bytes()
    require(len(secret) >= 32, "weak_witness_secret")
    import MetaTrader5 as api
    require(api.initialize(path=str(args.terminal / "terminal64.exe"),
                           timeout=15000), "witness_terminal_init")
    try:
        verify(api, args.login, args.terminal)
        require(PureWindowsPath(api.terminal_info().path)
                == PureWindowsPath(args.terminal), "witness_terminal_path")
        next_seq = {MINI: 0, FULL: 0}
        # Three consecutive intervals are required by Evidence.  When the
        # witness is started during the session, begin two closed windows back
        # instead of replaying the whole day with a current receipt timestamp.
        from qf_mt5_calibration_shadow import session_window
        window = session_window(args.session_date)
        start, end = window["start_epoch_raw"], window["end_epoch_raw"]
        require(start-2700 <= time.time() < end, "witness_date")
        now = min(time.time(), end)
        first_end = max(start + 10, (int(now // 10) - 2) * 10)
        next_end = int(first_end * 1000)
        while time.time() < end:
            now_msc = int(time.time() * 1000)
            if now_msc < next_end + 10:
                time.sleep(.005)
                continue
            for symbol in (MINI, FULL):
                verify(api, args.login, args.terminal)
                payload = stable_interval(
                    api, symbol, next_end - 10000, next_end,
                    receipt_msc=lambda: int(time.time() * 1000), segment=1,
                    first_seq=next_seq[symbol], secret=secret,
                    session_date=args.session_date,
                    pause=lambda: time.sleep(.005), max_reads=3)
                publish(args.root / args.session_date / symbol / (str(next_end) + ".json"),
                        payload)
                next_seq[symbol] = payload["last_seq"] + 1
            next_end += 10000
    finally:
        api.shutdown()


if __name__ == "__main__":
    main()
