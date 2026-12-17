import json,tempfile,unittest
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

class Integrated(unittest.TestCase):
    def setUp(self):
        self.d=tempfile.TemporaryDirectory(); self.addCleanup(self.d.cleanup)
        self.dir=Path(self.d.name); self.ledger=self.dir/"state.sqlite"
        self.journal=self.dir/"signals.jsonl"
        self.journal.write_text(json.dumps({
          "event":"prediction","key":"k1","model":DIRECTIONAL_MODEL,
          "target":DIRECTIONAL_TARGET,"side":1,"probability":0.53,
          "persisted_utc":NOW-.4,"deadline_utc":NOW+30,
          "mini_input_utc":NOW-.8,"full_input_utc":NOW-1.4,
          "clock_verified":True,"causal_integrity":True})+"\n")
        self.api=Api()
        self.runner=IntegratedRunner(self.api,login=777,ledger=self.ledger,
            terminal_path=TERMINAL,clock=lambda:NOW,armed=True,poll_seconds=0.01,max_supervise_seconds=0.05)
    def test_signal_order_position_exit_journal(self):
        self.assertEqual(self.runner.run_once(self.journal),"closed_reconciled_flat")
        self.assertEqual(len(self.api.sent),1)
        self.assertEqual(self.api.sent[0]["symbol"],MINI)
    def test_restart_no_duplicate(self):
        self.assertEqual(self.runner.run_once(self.journal),"closed_reconciled_flat")
        r2=IntegratedRunner(self.api,login=777,ledger=self.ledger,
            terminal_path=TERMINAL,clock=lambda:NOW,armed=True,poll_seconds=0.01,max_supervise_seconds=0.05)
        # Closed state allows reading signal, Dispatcher slot blocks duplicate.
        self.assertTrue(r2.run_once(self.journal).startswith("no_entry_"))
        self.assertEqual(len(self.api.sent),1)
    def test_real_account_blocked(self):
        self.api.a.trade_mode=2
        self.assertEqual(self.runner.run_once(self.journal),"no_entry_not_verified_demo")
        self.assertFalse(self.api.sent)
    def test_stale_signal_blocked(self):
        e=json.loads(self.journal.read_text()); e["persisted_utc"]=NOW-10
        self.journal.write_text(json.dumps(e)+"\n")
        self.assertTrue(self.runner.run_once(self.journal).startswith("no_entry_"))
        self.assertFalse(self.api.sent)
    def test_below_cut_abstains(self):
        e=json.loads(self.journal.read_text()); e["probability"]=0.52
        self.journal.write_text(json.dumps(e)+"\n")
        self.assertEqual(self.runner.run_once(self.journal),"abstain")
        self.assertFalse(self.api.sent)
    def test_uncertain_send_blocks_new_entry(self):
        self.api.ret=None
        out=self.runner.run_once(self.journal)
        self.assertTrue(out.startswith("uncertain"))
        self.assertEqual(len(self.api.sent),1)

if __name__=="__main__": unittest.main()
