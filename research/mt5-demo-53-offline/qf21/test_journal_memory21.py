import os
import tempfile
import tracemalloc
import unittest

from qf_mt5_calibration_shadow import ShadowJournal


class StreamingJournalTests(unittest.TestCase):
    def header(self):
        return {
            "session_date": "2026-12-23",
            "mini": "WDOF27",
            "full": "DOLF27",
            "asset": "WDO",
            "hypothesis": "paired_original",
            "shift_seconds": 10800,
            "prospective": True,
            "model_pins": {"paired_original": "test-pin"},
        }

    def test_long_append_and_restart_have_bounded_memory(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "shadow.jsonl")
            tracemalloc.start()
            journal = ShadowJournal(path)
            journal.ensure_header(self.header())
            for poll in range(5000):
                journal.append({
                    "type": "heartbeat",
                    "poll": poll,
                    "funnel_diagnosis": {
                        "counts": {"journal_acks": poll},
                    },
                    "pending_outcomes_total": poll % 100,
                })
            journal.close()
            current_before, peak_before = tracemalloc.get_traced_memory()

            recovered = ShadowJournal(path)
            current_after, peak_after = tracemalloc.get_traced_memory()
            self.assertEqual(5001, recovered.count)
            self.assertEqual("header", recovered.header["type"])
            self.assertIsNotNone(recovered.last_hash)
            self.assertIsNone(recovered._memory_entries)
            self.assertLess(max(peak_before, peak_after), 2_000_000)
            self.assertLess(current_after, 500_000)
            recovered.close()
            tracemalloc.stop()

    def test_read_from_keeps_pilot_cursor_semantics(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "shadow.jsonl")
            journal = ShadowJournal(path)
            journal.ensure_header(self.header())
            cursor = journal.count
            journal.append({"type": "heartbeat", "poll": 1})
            journal.append({"type": "abstention", "reason": "test"})
            recent = journal.read_from(cursor)
            self.assertEqual(["heartbeat", "abstention"],
                             [entry["type"] for entry in recent])
            journal.close()


if __name__ == "__main__":
    unittest.main()
