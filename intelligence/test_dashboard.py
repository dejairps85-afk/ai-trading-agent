"""Offline integration with the actual native producer from the parent checkout.
All records in temporary directories are synthetic test fixtures, never operational.
"""
import json
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch
from http.client import HTTPConnection
from http.server import HTTPServer
from threading import Thread

from dashboard import read_snapshot, handler_for, AppendSnapshot, observation_progress, MODEL, TARGET, SERVER
from market import sample
from qf_mt5_calibration_shadow import ShadowJournal, Mt5ShadowRunner
from session21 import DAY, START, END, CLOCK_SHIFT, MINI, FULL, observe
import test_session21


class DashboardTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "shadow.jsonl"
        self.now = START + 60
        self.pin = "a"*64

    def writer(self, mode="demo"):
        j = ShadowJournal(str(self.path))
        self.addCleanup(j.close)
        j.ensure_header(dict(session_date=DAY, mini=MINI, full=FULL, asset="WDO",
            hypothesis="test-only", shift_seconds=CLOCK_SHIFT, prospective=True,
            model_pins={MODEL:self.pin}, account_mode=mode, account_server=SERVER,
            execution_surface="none_read_only"))
        return j

    def decision(self, j, *, ack=True, allowed=True, probability=.55, kind="prediction"):
        r=j.append(dict(type=kind, source="MT5", session=DAY, mini=MINI, full=FULL,
            model=MODEL, model_pin=self.pin, target=TARGET, prospective=True,
            contract=MINI, candidate_side=1, probability=probability, key="test",
            feature_cutoff_epoch=self.now-3, inference_completed_at_epoch=self.now-2,
            target_start_epoch=self.now+1, quality={"feed_gate":{MODEL:{"allowed":allowed,"reason":"ok" if allowed else "coverage_missing"}}}))
        if ack:
            j.append(dict(type="prediction_persisted", ref_seq=r["seq"], ref_type=kind,
                model=MODEL,key="test",eligible=True,logged_before_outcome=True,persisted_at_epoch=self.now-1))
        return r

    def heartbeat(self,j,**kw):
        j.append(dict(type="heartbeat",poll=7,at_epoch=self.now,account_mode="demo",account_server=SERVER,**kw))

    def test_missing(self):
        self.assertEqual(read_snapshot(self.path)["status"],"waiting")

    def test_native_producer_to_dashboard(self):
        # Execute the existing native observer with the repository's simulated API,
        # not a manually authored journal. It must abstain without coverage proof.
        s=test_session21.Session();s.setUp()
        self.addCleanup(s.doCleanups)
        def ticks(symbol,start,end,flags):
            return [dict(time=t,bid=5639.5,ask=5640.5,last=5640.,volume=300,
                         time_msc=t*1000,flags=56|0x500,volume_real=300.)
                    for t in range(start,end+1)]
        s.api.copy_ticks_range=ticks
        def advance(_): s.now=END
        with patch("session21.Mt5ShadowRunner",wraps=Mt5ShadowRunner) as ctor:
            ctor._rows=Mt5ShadowRunner._rows
            ctor.side_effect=lambda *a,**kw: Mt5ShadowRunner(*a,allow_fixture=True,**kw)
            observe(s.api,s.models,s.root,777,__import__("test_demo_dispatch").TERMINAL,lambda:s.now,advance)
        path=s.root/("QF-"+DAY)/"shadow.jsonl"
        before=path.read_bytes()
        view=read_snapshot(path,START+61)
        self.assertEqual(view["status"],"observed",view)
        self.assertGreater(view["totals"]["abstentions"],0)
        self.assertEqual(view["totals"]["predictions"],0)
        self.assertIsNone(view["financial"])
        self.assertFalse(s.api.sent)
        self.assertEqual(before,path.read_bytes())
        ranges=path.with_name("ranges.jsonl")
        original=ranges.read_bytes()
        chart=sample(ranges,view["contracts"])
        self.assertEqual(chart["status"],"sample")
        self.assertTrue(chart["symbols"])
        self.assertEqual(original,ranges.read_bytes())

    def test_ack_gate_and_cut(self):
        j=self.writer()
        self.decision(j)
        self.decision(j,ack=False)
        self.decision(j,allowed=False)
        self.decision(j,probability=.52)
        self.heartbeat(j)
        s=read_snapshot(self.path,self.now)
        self.assertEqual(s["totals"]["predictions"],4)
        self.assertEqual(s["totals"]["candidates"],1)
        self.assertEqual(s["totals"]["unconfirmed"],1)

    def test_stale_future(self):
        self.heartbeat(self.writer())
        self.assertEqual(read_snapshot(self.path,self.now+21)["status"],"stale")
        self.assertEqual(read_snapshot(self.path,self.now-3)["status"],"invalid")

    def test_real_blocked(self):
        self.heartbeat(self.writer("real"))
        self.assertEqual(read_snapshot(self.path,self.now)["status"],"blocked")

    def test_connection_change_blocked(self):
        j=self.writer()
        j.append({"type":"connection_provenance","current":{"account_mode":"real","account_server":SERVER}})
        self.assertEqual(read_snapshot(self.path,self.now)["status"],"blocked")

    def test_partial_never_truncated(self):
        j=self.writer();self.heartbeat(j);j.close()
        with self.path.open("ab") as f:f.write(b'{"type":"prediction"')
        before=self.path.read_bytes()
        result=read_snapshot(self.path,self.now)
        self.assertTrue(result["partial_tail"])
        self.assertEqual(before,self.path.read_bytes())

    def test_hash_failure(self):
        j=self.writer();self.heartbeat(j);j.close()
        self.path.write_bytes(self.path.read_bytes().replace(b'"poll": 7',b'"poll": 8'))
        result=read_snapshot(self.path,self.now)
        self.assertEqual(result["status"],"invalid")
        self.assertIsNone(result["totals"])

    def test_http_only_get_and_host(self):
        server=HTTPServer(("127.0.0.1",0),handler_for(self.path,0))
        # Rebind handler with actual ephemeral port for strict host check.
        server.RequestHandlerClass=handler_for(self.path,server.server_port)
        thread=Thread(target=server.serve_forever,daemon=True);thread.start()
        self.addCleanup(server.server_close);self.addCleanup(server.shutdown)
        c=HTTPConnection("127.0.0.1",server.server_port,timeout=3)
        self.addCleanup(c.close)
        c.request("GET","/api/snapshot")
        r=c.getresponse();self.assertEqual(r.status,200);self.assertEqual(json.loads(r.read())["status"],"waiting")
        for route, expected in (("/", b"QuantumFlow"),("/app.js", b"/api/snapshot"),("/style.css", b"@media")):
            c.request("GET",route)
            r=c.getresponse();self.assertEqual(r.status,200)
            self.assertIn(expected,r.read())
            self.assertEqual(r.getheader("Cache-Control"),"no-store")
        self.now=time.time()
        self.heartbeat(self.writer())
        c.request("GET","/api/snapshot")
        r=c.getresponse();self.assertEqual(r.status,200)
        self.assertEqual(json.loads(r.read())["totals"]["entries"],2)
        c.request("POST","/api/snapshot");r=c.getresponse();self.assertEqual(r.status,501);r.read()
        c.request("GET","/api/snapshot",headers={"Host":"untrusted.example"});r=c.getresponse();self.assertEqual(r.status,403);r.read()
        c.request("GET","/../../etc/passwd");r=c.getresponse();self.assertEqual(r.status,404);r.read()


    def test_incremental_append_and_equivalence(self):
        reader=AppendSnapshot(self.path)
        self.assertEqual(reader.update(self.now)["status"],"waiting")
        j=self.writer()
        self.heartbeat(j)
        first=reader.update(self.now)
        self.assertEqual(first["status"],"observed")
        self.decision(j)
        self.heartbeat(j)
        second=reader.update(self.now)
        direct=read_snapshot(self.path,self.now)
        self.assertEqual(second["totals"],direct["totals"])
        self.assertEqual(second["decisions"],direct["decisions"])
        self.assertGreater(second["scan"]["bytes_read"],first["scan"]["bytes_read"])
        self.assertEqual(reader.update(self.now)["totals"],second["totals"])

    def test_incremental_partial_and_boundary_failure(self):
        j=self.writer(); self.heartbeat(j);j.close()
        reader=AppendSnapshot(self.path)
        reader.update(self.now)
        with self.path.open("ab") as f:f.write(b'{"type":')
        self.assertTrue(reader.update(self.now)["partial_tail"])
        self.path.write_bytes(self.path.read_bytes().replace(b'"poll": 7',b'"poll": 8'))
        self.assertEqual(reader.update(self.now)["status"],"invalid")

    def test_incremental_bounded_catchup(self):
        j=self.writer();self.decision(j);self.heartbeat(j);j.close()
        reader=AppendSnapshot(self.path,budget=1)
        for _ in range(10):
            r=reader.update(self.now)
            if r["status"]=="observed":break
            self.assertIn(r["status"],("catching_up","waiting"))
        self.assertEqual(r["status"],"observed")
        self.assertEqual(r["totals"]["candidates"],1)

    def test_private_host_exact_and_write_rejected(self):
        server=HTTPServer(("127.0.0.1",0),handler_for(self.path,0))
        server.RequestHandlerClass=handler_for(self.path,server.server_port,private_host="device.example.ts.net",incremental=True)
        thread=Thread(target=server.serve_forever,daemon=True);thread.start()
        self.addCleanup(server.server_close);self.addCleanup(server.shutdown)
        c=HTTPConnection("127.0.0.1",server.server_port,timeout=3);self.addCleanup(c.close)
        c.request("GET","/api/snapshot",headers={"Host":"device.example.ts.net"});r=c.getresponse();self.assertEqual(r.status,200);r.read()
        c.request("GET","/",headers={"Host":"other.example.ts.net"});r=c.getresponse();self.assertEqual(r.status,403);r.read()
        c.request("POST","/api/snapshot",headers={"Host":"device.example.ts.net"});r=c.getresponse();self.assertEqual(r.status,501);r.read()

    def test_observation_only_allowlisted_stage(self):
        audit=self.path.with_name("observe.jsonl")
        audit.write_text('{"event":"pin_ok","utc":1}\n{"event":"private_unrecognized","utc":2}\n',encoding="utf-8")
        s=observation_progress(audit,None)
        self.assertEqual(s["timestamp"],1)
        self.assertNotIn("private_unrecognized",json.dumps(s))


if __name__ == "__main__":
    unittest.main()
