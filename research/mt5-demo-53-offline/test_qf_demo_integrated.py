import hashlib,json,tempfile,unittest
from datetime import datetime,timezone
from pathlib import Path
from types import SimpleNamespace as NS
from qf_demo_integrated import IntegratedRunner
from demo_dispatch import MAGIC,MINI
from gate import DIRECTIONAL_MODEL,DIRECTIONAL_TARGET
from test_demo_dispatch import Stub,TERMINAL,NOW

class Api(Stub):
    def __init__(self):
        super().__init__(); self.pos=[]; self.polls=0
    def positions_get(self):
        self.polls+=1
        if self.sent and self.ret is not None and self.polls<4:
            return [NS(magic=MAGIC,symbol=MINI,sl=5696,tp=5704.5,volume=1.0,ticket=99)]
        return self.pos
    def orders_get(self): return []
    def _deals(self):
        if not (self.sent and self.ret is not None): return []
        d=dict(magic=MAGIC,symbol=MINI,volume=1.0,profit=0,commission=0,swap=0,fee=0)
        return [NS(ticket=11,order=10,position_id=99,entry=0,type=0,**d),
                NS(ticket=55,order=12,position_id=99,entry=1,type=1,**d)]
    def history_deals_get(self,a=None,b=None,*,ticket=None,position=None):
        # Faithful to MetaTrader5: `ticket` is an ORDER ticket (DEAL_ORDER),
        # `position` is DEAL_POSITION_ID, otherwise a date range.
        deals=self._deals()
        if ticket is not None: return [x for x in deals if x.order==ticket]
        if position is not None: return [x for x in deals if x.position_id==position]
        return deals

class Integrated(unittest.TestCase):
    def setUp(self):
        self.d=tempfile.TemporaryDirectory(); self.addCleanup(self.d.cleanup)
        self.dir=Path(self.d.name); self.ledger=self.dir/"state.sqlite"
        self.journal=self.dir/"signals.jsonl"
        self.write_native(probability=0.53,persisted=NOW-.4)
        self.api=Api()
        self.runner=IntegratedRunner(self.api,login=777,ledger=self.ledger,
            terminal_data_path=TERMINAL,clock=lambda:NOW,armed=True,authorized_session="2026-12-17",clock_verified=True,poll_seconds=0.01,max_supervise_seconds=0.05)

    def write_native(self,probability=0.53,persisted=None,prospective=True,eligible=True,key="2026-12-17|123"):
        persisted=NOW-.4 if persisted is None else persisted
        entries=[
          {"type":"header","session_date":"2026-12-17","mini":MINI,"full":"DOLF27","asset":"WDO","prospective":prospective},
          {"type":"prediction","model":DIRECTIONAL_MODEL,"key":key,"session":"2026-12-17","bin":123,"asset":"WDO","source":"MT5","arm":DIRECTIONAL_MODEL,"contract":MINI,"mini":MINI,"full":"DOLF27","target":DIRECTIONAL_TARGET,"horizon_s":10,"candidate_side":1,"probability":probability,"feature_cutoff_epoch":NOW-1.0,"event_timestamp_epoch":NOW-1.0,"inference_completed_at_epoch":NOW-.6,"target_start_epoch":NOW+0.6,"target_deadline_epoch":NOW+11.6,"prospective":prospective},
        ]
        entries.append({"type":"prediction_persisted","model":DIRECTIONAL_MODEL,"key":key,"ref_seq":1,"ref_type":"prediction","persisted_at_epoch":persisted,"eligible":eligible,"logged_before_outcome":True})
        prev=None; lines=[]
        for i,e in enumerate(entries):
            e=dict(e,seq=i,prev_hash=prev)
            e["entry_hash"]=hashlib.sha256(json.dumps(e,sort_keys=True,separators=(",",":"),ensure_ascii=False).encode()).hexdigest()
            prev=e["entry_hash"]; lines.append(json.dumps(e,sort_keys=True))
        self.journal.write_text("\n".join(lines)+"\n")
    def test_signal_order_position_exit_journal(self):
        self.assertEqual(self.runner.run_once(self.journal),"closed_reconciled_flat")
        self.assertEqual(len(self.api.sent),1)
        self.assertEqual(self.api.sent[0]["symbol"],MINI)
    def test_restart_no_duplicate(self):
        self.assertEqual(self.runner.run_once(self.journal),"closed_reconciled_flat")
        r2=IntegratedRunner(self.api,login=777,ledger=self.ledger,
            terminal_data_path=TERMINAL,clock=lambda:NOW,armed=True,authorized_session="2026-12-17",clock_verified=True,poll_seconds=0.01,max_supervise_seconds=0.05)
        # Closed state allows reading signal, Dispatcher slot blocks duplicate.
        self.assertEqual(r2.run_once(self.journal),"waiting_duplicate_signal")
        self.assertEqual(len(self.api.sent),1)
    def test_real_account_blocked(self):
        self.api.a.trade_mode=2
        self.assertEqual(self.runner.run_once(self.journal),"no_entry_not_verified_demo")
        self.assertFalse(self.api.sent)
    def test_stale_signal_blocked(self):
        self.write_native(persisted=NOW-10)
        self.assertEqual(self.runner.run_once(self.journal),"waiting_no_eligible_signal")
        self.assertFalse(self.api.sent)
    def test_below_cut_abstains(self):
        self.write_native(probability=0.52)
        self.assertEqual(self.runner.run_once(self.journal),"abstain")
        self.assertFalse(self.api.sent)
    def test_uncertain_send_blocks_new_entry(self):
        self.api.ret=None
        out=self.runner.run_once(self.journal)
        self.assertTrue(out.startswith("uncertain"))
        self.assertEqual(len(self.api.sent),1)


    def test_diagnostic_journal_rejected(self):
        self.write_native(prospective=False)
        self.assertEqual(self.runner.run_once(self.journal),"waiting_no_eligible_signal")
        self.assertFalse(self.api.sent)
    def test_loop_multiple_events_until_eligible(self):
        self.write_native(probability=0.52)
        calls={"n":0}
        def stop():
            calls["n"]+=1
            if calls["n"]==2:
                self.write_native(probability=0.53,key="2026-12-17|124")
            return False
        out=self.runner.run_forever(self.journal,max_iterations=5,stop=stop,sleep=lambda s:None)
        self.assertEqual(out,"closed_reconciled_flat")
        self.assertEqual(len(self.api.sent),1)
    def test_sqlite_closed_rename(self):
        self.assertEqual(self.runner.run_once(self.journal),"closed_reconciled_flat")
        renamed=self.dir/"renamed.sqlite"
        self.ledger.rename(renamed)  # WinError32 regression: no open handle
        self.assertTrue(renamed.exists())
    def test_flat_without_exit_deal_not_reconciled(self):
        self.api.history_deals_get=lambda *a,**k: []
        out=self.runner.run_once(self.journal)
        self.assertEqual(out,"uncertain_supervise_timeout")

if __name__=="__main__": unittest.main()
