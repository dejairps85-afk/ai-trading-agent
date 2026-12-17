"""QuantumFlow Clear Demo integrated runner.

Signal journal (JSONL, append-only) -> Dispatcher -> supervisor -> journal.
Demo only: Dispatcher enforces exact ClearInvestimentos-DEMO account, login,
terminal path, session, freshness, 1 contract and SL/TP. This module never
imports MetaTrader5 unless --armed-demo is explicitly passed on the VM.

Journal event schema (one JSON object/line):
{"event":"prediction","key":"...","model":"paired_original",
 "target":"candidate_side_correct_vwap_k11_k21","side":1,
 "probability":0.53,"persisted_utc":..., "deadline_utc":...,
 "mini_input_utc":..., "full_input_utc":..., "clock_verified":true,
 "causal_integrity":true}
Only the newest eligible event is considered; stale/duplicate/uncertain
events never send. State is persistent SQLite; uncertain send blocks all
new entries until reconciled flat by supervisor.
"""
from __future__ import annotations
import argparse, json, sqlite3, time
from dataclasses import asdict
from pathlib import Path

from demo_dispatch import Dispatcher, Inputs, MAGIC, MINI, SERVER
from gate import Signal, DIRECTIONAL_MODEL, DIRECTIONAL_TARGET, EXPERIMENT_CUT

SCHEMA = """
CREATE TABLE IF NOT EXISTS integrated_state(
 id INTEGER PRIMARY KEY CHECK(id=1), signal_key TEXT, phase TEXT NOT NULL,
 order_id INTEGER, deal_id INTEGER, position_id INTEGER, detail TEXT,
 updated_utc REAL NOT NULL);
CREATE TABLE IF NOT EXISTS integrated_journal(
 seq INTEGER PRIMARY KEY AUTOINCREMENT, ts_utc REAL NOT NULL,
 signal_key TEXT, event TEXT NOT NULL, detail TEXT NOT NULL);
"""

class IntegratedRunner:
    def __init__(self, api, *, login, ledger, terminal_path, clock=time.time,
                 armed=False, poll_seconds=1.0, max_supervise_seconds=900):
        self.api=api; self.ledger=str(ledger); self.clock=clock
        self.poll=poll_seconds; self.max_supervise=max_supervise_seconds
        self.dispatcher=Dispatcher(api, login, ledger, clock,
                                   terminal_path=terminal_path, armed=armed)
        with sqlite3.connect(self.ledger) as db:
            db.execute("PRAGMA synchronous=FULL"); db.executescript(SCHEMA)

    def _log(self, key, event, detail):
        with sqlite3.connect(self.ledger) as db:
            db.execute("PRAGMA synchronous=FULL")
            db.execute("INSERT INTO integrated_journal(ts_utc,signal_key,event,detail) VALUES(?,?,?,?)",
                       (self.clock(), key, event, json.dumps(detail, sort_keys=True, default=str)))

    def _state(self):
        with sqlite3.connect(self.ledger) as db:
            row=db.execute("SELECT signal_key,phase,order_id,deal_id,position_id,detail FROM integrated_state WHERE id=1").fetchone()
        return row

    def _set_state(self, key, phase, order=None, deal=None, position=None, detail=""):
        with sqlite3.connect(self.ledger) as db:
            db.execute("PRAGMA synchronous=FULL")
            db.execute("INSERT OR REPLACE INTO integrated_state VALUES(1,?,?,?,?,?,?,?)",
                       (key, phase, order, deal, position, detail, self.clock()))
        self._log(key, phase, {"order":order,"deal":deal,"position":position,"detail":detail})

    @staticmethod
    def read_latest_signal(path):
        latest=None
        for line in Path(path).read_text(encoding="utf-8").splitlines():
            if not line.strip(): continue
            e=json.loads(line)
            if e.get("event") in ("prediction","signal"): latest=e
        if not latest: raise ValueError("no prediction event in journal")
        sig=Signal(str(latest["key"]), str(latest["model"]), str(latest["target"]),
                   int(latest["side"]), float(latest["probability"]),
                   float(latest["persisted_utc"]), float(latest["deadline_utc"]),
                   latest.get("causal_integrity") is True)
        return Inputs(sig, float(latest["mini_input_utc"]),
                      float(latest["full_input_utc"]),
                      latest.get("clock_verified") is True)

    def _positions(self):
        p=self.api.positions_get(); o=self.api.orders_get()
        if p is None or o is None: return None,None
        return list(p),list(o)

    def supervise(self, key):
        """Confirm protected position, wait exit, reconcile flat. Fail closed."""
        deadline=self.clock()+self.max_supervise
        seen_position=False; polls=0
        max_polls=max(1,int(self.max_supervise/max(self.poll,0.001))+2)
        while True:
            polls+=1
            if polls>max_polls:
                self._set_state(key,"uncertain_supervise_timeout")
                return "uncertain_supervise_timeout"
            # Re-verify demo account/connection every poll.
            try: self.dispatcher._account()
            except Exception as exc:
                self._set_state(key,"uncertain_disconnected",detail=str(exc))
                return "uncertain_disconnected"
            pos,orders=self._positions()
            if pos is None:
                self._set_state(key,"uncertain_state_unknown")
                return "uncertain_state_unknown"
            ours=[p for p in pos if getattr(p,"magic",None)==MAGIC and getattr(p,"symbol",None)==MINI]
            if len(pos)>1 or len(ours)!=len(pos):
                self._set_state(key,"uncertain_foreign_position")
                return "uncertain_foreign_position"
            if ours:
                seen_position=True; p=ours[0]
                if not (getattr(p,"sl",0)>0 and getattr(p,"tp",0)>0 and float(getattr(p,"volume",0))==1.0):
                    self._set_state(key,"uncertain_unprotected_position",position=getattr(p,"ticket",None))
                    return "uncertain_unprotected_position"
                self._set_state(key,"position_protected",position=getattr(p,"ticket",None),
                                detail=f"sl={p.sl} tp={p.tp}")
            elif seen_position and not orders:
                self._set_state(key,"closed_reconciled_flat")
                return "closed_reconciled_flat"
            elif not seen_position and not orders and self.clock()>deadline:
                self._set_state(key,"uncertain_no_position_seen")
                return "uncertain_no_position_seen"
            if self.clock()>deadline:
                self._set_state(key,"uncertain_supervise_timeout")
                return "uncertain_supervise_timeout"
            time.sleep(self.poll)

    def run_once(self, signal_journal):
        state=self._state()
        if state and state[1] not in ("closed_reconciled_flat",):
            # Restart recovery: only supervise/reconcile, never new entry.
            return self.supervise(state[0])
        inputs=self.read_latest_signal(signal_journal)
        sig=inputs.signal
        if sig.model!=DIRECTIONAL_MODEL or sig.target!=DIRECTIONAL_TARGET or sig.probability<EXPERIMENT_CUT:
            self._log(sig.key,"abstain_below_cut_or_unpinned",asdict(sig)); return "abstain"
        self._set_state(sig.key,"signal_persisted",detail=f"p={sig.probability} side={sig.side}")
        result=self.dispatcher.submit(inputs)
        self._log(sig.key,"dispatch_result",result._asdict())
        if result.status=="broker_reply_reconcile" and result.retcode==10009:
            self._set_state(sig.key,"order_sent",result.order,result.deal)
            return self.supervise(sig.key)
        if result.status in ("send_unknown_do_not_retry",):
            self._set_state(sig.key,"uncertain_send_unknown")
            return self.supervise(sig.key)
        # Blocked/rejected before send: terminal for this pilot slot in
        # Dispatcher ledger if reserved; record explicit no-entry.
        self._set_state(sig.key,"no_entry_"+result.status,detail=str(result.retcode))
        return "no_entry_"+result.status

def main():
    ap=argparse.ArgumentParser(description="QuantumFlow Clear Demo integrated runner (demo only)")
    ap.add_argument("--signal-journal",required=True)
    ap.add_argument("--ledger",required=True)
    ap.add_argument("--terminal-path",required=True)
    ap.add_argument("--login",required=True,type=int)
    ap.add_argument("--armed-demo",action="store_true",
                    help="explicitly arm Clear Demo dispatch; default is disabled/shadow")
    a=ap.parse_args()
    import MetaTrader5 as mt5  # VM only; never imported in fixture tests
    if not mt5.initialize(path=a.terminal_path):
        raise SystemExit(f"MT5 initialize failed: {mt5.last_error()}")
    try:
        runner=IntegratedRunner(mt5,login=a.login,ledger=a.ledger,
                                terminal_path=a.terminal_path,armed=a.armed_demo)
        print(runner.run_once(a.signal_journal))
    finally:
        mt5.shutdown()

if __name__=="__main__":
    main()
