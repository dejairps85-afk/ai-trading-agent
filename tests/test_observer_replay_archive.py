import json
import tempfile
import unittest
from pathlib import Path
from datetime import datetime,timedelta,timezone
from futures_lab.observer_replay_archive import replay_to_archive
from futures_lab.observer_archive import ObserverArchive

class ObserverReplayArchiveTests(unittest.TestCase):
    def make(self,root,duplicate=False):
        p=Path(root)/"events.jsonl"
        t=datetime(2026,12,3,14,tzinfo=timezone.utc)
        rows=[dict(symbol="WINZ26",trade_id=str(i if not duplicate else 0),timestamp=(t+timedelta(milliseconds=ms)).isoformat(),price_ticks=100+i,quantity=50,side="buy") for i,ms in enumerate((0,90,110,200,210))]
        p.write_text("".join(json.dumps(r)+"\n" for r in rows))
        return p,Path(root)/"memory.sqlite"
    def replay(self,p,db):
        return replay_to_archive(p,db,symbol="WINZ26",session_date="2026-12-03",response_settings=dict(observation_ms=100,latency_ms=10,horizon_ms=100))
    def test_full_cycle_persists_and_deduplicates(self):
        with tempfile.TemporaryDirectory() as d:
            p,db=self.make(d)
            r=self.replay(p,db)
            self.assertEqual(r["report"]["study"]["completed_windows"],1)
            self.assertTrue(r["saved"]["inserted"])
            self.assertFalse(r["report"]["live_connection_verified"])
            self.assertFalse(self.replay(p,db)["saved"]["inserted"])
            a=ObserverArchive(db)
            self.assertEqual(a.inventory()["archived_reports"],1)
            self.assertEqual(a.inventory()["independent_sessions_confirmed"],0)
            a.close()
    def test_duplicate_trades_preserve_failed_report_only(self):
        with tempfile.TemporaryDirectory() as d:
            p,db=self.make(d,True)
            r=self.replay(p,db)
            self.assertIsNone(r["report"]["study"])
            self.assertEqual(r["inventory"]["failed_reports"],1)
    def test_bad_json_no_archive(self):
        with tempfile.TemporaryDirectory() as d:
            p,db=self.make(d);p.write_text("not JSON")
            with self.assertRaises(ValueError):self.replay(p,db)
            self.assertFalse(db.exists())
    def test_source_cannot_be_archive(self):
        with tempfile.TemporaryDirectory() as d:
            p,db=self.make(d)
            with self.assertRaises(ValueError):self.replay(p,p)
