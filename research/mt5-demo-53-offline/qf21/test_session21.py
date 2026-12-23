import json
import tempfile
import unittest
from datetime import datetime, timezone
from io import StringIO
from pathlib import Path
from unittest.mock import patch
from qf_mt5_calibration_shadow import (Mt5ShadowRunner, _fixture_model,
    session_window)
from qf_dol_watermark import CoverageProof
from test_qf_demo_integrated import Api
from test_demo_dispatch import TERMINAL
from session21 import (DAY, MINI, FULL, PAIR, START, CLOCK_SHIFT, observe,
    CoverageSnapshot, GlobalHealth, Reader, reserve, model_file, connect_gate,
    bootstrap_from)
from bridge21 import Pilot


class Session(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.api = Api()
        self.api.COPY_TICKS_ALL = 0
        self.api.copy_ticks_range = lambda *args: []
        self.now = START+60.3
        self.api.q.time_msc = int((self.now-CLOCK_SHIFT-.2)*1000)
        self.model = _fixture_model("qf008-rf-classifier-v1",PAIR)
        self.pin = self.model["manifest_sha256"]
        self.models = {PAIR:(self.model,self.pin)}

    def cycle(self, missing=False, ready=True, armed=True):
        runner = Mt5ShadowRunner(self.api, self.models, mini=MINI, full=FULL,
            session_date=DAY, shift_seconds=CLOCK_SHIFT, hypothesis="test",
            allow_fixture=True, prospective=True, clock=lambda:self.now,
            journal_path=str(self.root/"test.jsonl"), poll_interval_s=.4)
        self.addCleanup(runner.journal.close)
        def snapshot(cut, now):
            symbols = (MINI,) if missing else (MINI,FULL)
            proofs = {s:CoverageProof(s,cut,now,"test-only",True) for s in symbols}
            return CoverageSnapshot(GlobalHealth(), proofs, {}, {s:now for s in symbols})
        with patch.object(runner,"allow_fixture",False):
            pilot = Pilot(self.api,runner,login=777,terminal=TERMINAL,
                ledger=self.root/"pilot.sqlite",pin=self.pin,snapshot=snapshot,
                independently_ready=lambda:ready,clock=lambda:self.now,armed=armed)
        # Replace only the bin builder upstream of the actual gate in this test.
        return pilot,runner

    def exercise(self, real=False, weak=False, **opts):
        record = dict(key=DAY+"|33350",session=DAY,bin=33350,asset="WDO",
            mini=MINI,full=FULL,contract=MINI,feature_cutoff_epoch=START+60,
            event_timestamp_epoch=START+60,target_start_epoch=START+61,
            target_deadline_epoch=START+72,candidate_sides={PAIR:1},
            features={PAIR:[float(weak)]*len(self.model["feature_names"])})
        with patch.object(Mt5ShadowRunner,"_closed_bin_records",lambda _: [record]):
            pilot,runner = self.cycle(**opts)
            runner.poll(from_epoch=0,to_epoch=1)
        if real:
            self.api.a.trade_mode = 2
        result = pilot.after_poll()
        self.assertEqual(pilot.after_poll(),"no_new_bin")
        return result

    def test_demo_cycle(self):
        self.assertEqual(self.exercise(),"closed_reconciled_flat")
        self.assertEqual(len(self.api.sent),1)

    def test_missing_full(self):
        self.exercise(missing=True)
        self.assertFalse(self.api.sent)

    def test_clock_calendar(self):
        self.exercise(ready=False)
        self.assertFalse(self.api.sent)

    def test_real(self):
        self.exercise(real=True)
        self.assertFalse(self.api.sent)

    def test_cut(self):
        self.assertEqual(self.exercise(weak=True),"abstain")
        self.assertFalse(self.api.sent)

    def test_disabled(self):
        self.exercise(armed=False)
        self.assertFalse(self.api.sent)

    def test_folder_collision(self):
        reserve(self.root)
        with self.assertRaises(FileExistsError):
            reserve(self.root)

    def test_cli_fixture_rejected(self):
        p = self.root/"models.json"
        p.write_text(json.dumps({"models":{PAIR:dict(manifest=self.model,pin=self.pin)}}))
        with self.assertRaisesRegex(ValueError,"fixture"):
            model_file(p,self.pin)

    def test_wrong_day(self):
        with self.assertRaisesRegex(ValueError,"outside"):
            observe(self.api,self.models,self.root,777,TERMINAL,lambda:START-86400)

    def test_verify_reports_exact_identity_failure(self):
        from session21 import verify
        self.api.t.connected = False
        with self.assertRaisesRegex(ValueError,"demo_terminal_disconnected"):
            verify(self.api,777,TERMINAL)

    def test_reader_recovers_transient_disconnect_but_not_identity_change(self):
        stream=StringIO()
        calls=[0]
        original=self.api.terminal_info
        def terminal_info():
            calls[0]+=1
            info=original()
            info.connected = calls[0] >= 2
            return info
        self.api.terminal_info=terminal_info
        sleeps=[]
        Reader(self.api,777,TERMINAL,stream,lambda:self.now,
               retry_sleep=sleeps.append)
        self.assertEqual(sleeps,[.1])
        audit=[json.loads(x) for x in stream.getvalue().splitlines()]
        self.assertEqual(audit[0]["reason"],"demo_terminal_disconnected")
        self.api.a.login=778
        with self.assertRaisesRegex(ValueError,"demo_login_changed"):
            Reader(self.api,777,TERMINAL,StringIO(),lambda:self.now,
                   retry_sleep=lambda _:None)

    def test_live_gate_has_no_unproven_fallback(self):
        runner = type("Runner",(),{})()
        with self.assertRaisesRegex(ValueError,"coverage_source_required"):
            connect_gate(runner,None)

    def test_late_bootstrap_uses_latest_closed_bin_not_opening(self):
        self.assertEqual(bootstrap_from(START+60.3,START),START+50)
        self.assertEqual(bootstrap_from(START+9.9,START),START)
        self.assertEqual(bootstrap_from(START+10,START),START)

    def test_operational_window_is_not_provider_shifted(self):
        _pilot, runner = self.cycle()
        wall = session_window(DAY, 0)
        provider = session_window(DAY, CLOCK_SHIFT)
        self.assertEqual(runner.funnel["session_window"], wall)
        self.assertEqual(runner.funnel["provider_query_window"], provider)
        self.assertEqual(wall["end_labels_if_epoch_utc"]["utc"][:16],
                         "2026-12-21T17:00")
        self.assertEqual(wall["end_labels_if_epoch_utc"]
                         ["america_porto_velho"][:16],
                         "2026-12-21T13:00")
        self.assertEqual(provider["end_epoch_raw"],
                         wall["end_epoch_raw"] - CLOCK_SHIFT)

    def test_readonly_raw_to_journal(self):
        from session21 import END
        def ticks(symbol, start, end, flags):
            self.assertIsInstance(start, datetime)
            self.assertEqual(start.tzinfo, timezone.utc)
            self.assertEqual(start.timestamp(), START+50-CLOCK_SHIFT)
            start, end = int(start.timestamp()), int(end.timestamp())
            return [dict(time=t,bid=5639.5,ask=5640.5,last=5640.,volume=300,
                         time_msc=t*1000,flags=56|0x500,volume_real=300.)
                    for t in range(start,end+1)]
        self.api.copy_ticks_range = ticks
        def advance(_):
            self.now = END
        with patch("session21.Mt5ShadowRunner", wraps=Mt5ShadowRunner) as constructor:
            constructor._rows = Mt5ShadowRunner._rows
            constructor.side_effect = lambda *a,**kw: Mt5ShadowRunner(*a,allow_fixture=True,**kw)
            observe(self.api,self.models,self.root,777,TERMINAL,
                lambda:self.now,advance,
                snapshot_factory=lambda runner: (
                    lambda cutoff,now: CoverageSnapshot(GlobalHealth())))
        path = self.root/("QF-"+DAY)
        ranges = [json.loads(x) for x in
                  (path/"ranges.jsonl").read_text().splitlines()]
        self.assertEqual(len([x for x in ranges
                              if x.get("kind") == "range"]),2)
        bootstrap = [x for x in ranges if x.get("kind") == "bootstrap"]
        self.assertEqual(len(bootstrap),1)
        self.assertEqual(bootstrap[0]["from_epoch"],START+50)
        events = [json.loads(x) for x in (path/"shadow.jsonl").read_text().splitlines()]
        self.assertEqual(events[-1]["type"],"heartbeat")
        self.assertTrue(any(e["type"]=="abstention" for e in events))
        self.assertFalse(any(e["type"]=="prediction" for e in events))
        self.assertFalse(self.api.sent)

    def test_reader_retries_none_with_utc_datetimes_and_audit(self):
        stream = StringIO()
        calls = []
        sleeps = []
        def fetch(symbol, start, end, flags):
            calls.append((symbol,start,end,flags))
            if len(calls) < 3:
                return None
            return []
        self.api.copy_ticks_range = fetch
        self.api.last_error = lambda: (-1,"Terminal: Call failed")
        reader = Reader(self.api,777,TERMINAL,stream,lambda:self.now,
                        retry_sleep=sleeps.append)
        self.assertEqual(reader.copy_ticks_range(MINI,100,110,0),[])
        self.assertEqual(len(calls),3)
        self.assertTrue(all(isinstance(c[1],datetime) and
                            c[1].tzinfo == timezone.utc for c in calls))
        self.assertEqual(sleeps,[.15,.3])
        audit = [json.loads(x) for x in stream.getvalue().splitlines()]
        self.assertEqual([x["outcome"] for x in audit[:2]],
                         ["retry","retry"])
        self.assertEqual(audit[-1]["kind"],"range")
        self.assertEqual(audit[-1]["attempt"],3)

    def test_reader_fails_closed_after_bounded_retries(self):
        stream = StringIO()
        calls = []
        self.api.copy_ticks_range = lambda *args: calls.append(args)
        self.api.last_error = lambda: (-1,"Terminal: Call failed")
        reader = Reader(self.api,777,TERMINAL,stream,lambda:self.now,
                        retry_sleep=lambda _:None)
        with self.assertRaisesRegex(ValueError,"copy_failed:" + FULL):
            reader.copy_ticks_range(FULL,100,110,0)
        self.assertEqual(len(calls),3)
        audit = [json.loads(x) for x in stream.getvalue().splitlines()]
        self.assertEqual(len(audit),3)
        self.assertEqual(audit[-1]["outcome"],"abstain")
        self.assertFalse(any(x.get("kind") == "range" for x in audit))

    def test_reader_rejects_naive_datetime(self):
        reader = Reader(self.api,777,TERMINAL,StringIO(),lambda:self.now)
        with self.assertRaisesRegex(ValueError,"naive_copy_time"):
            reader.copy_ticks_range(MINI,datetime(2026,12,22),
                                    datetime(2026,12,22,0,0,1),0)
