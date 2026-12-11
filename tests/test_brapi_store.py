import unittest
from tempfile import TemporaryDirectory
from pathlib import Path
from decimal import Decimal
from futures_lab.brapi_store import save_snapshot

class StoreTests(unittest.TestCase):
    def test_idempotence_and_revision(self):
        s=dict(report=dict(symbol="WINM26",training_approved=False,records=[{"close":Decimal("123.45")}]),training_approved=False)
        with TemporaryDirectory() as d:
            a=save_snapshot(d,s)
            self.assertEqual(a,save_snapshot(d,s))
            s["report"]["records"][0]["close"]=Decimal("123.46")
            b=save_snapshot(d,s)
            self.assertNotEqual(a["path"],b["path"])
            self.assertEqual(len(list(Path(d).glob("*.json"))),2)
            Path(a["path"]).write_text("corrupt")
            s["report"]["records"][0]["close"]=Decimal("123.45")
            with self.assertRaises(ValueError):
                save_snapshot(d,s)
    def test_gate(self):
        with TemporaryDirectory() as d:
            with self.assertRaises(ValueError):
                save_snapshot(d,dict(report=dict(symbol="WINM26",training_approved=True),training_approved=False))
