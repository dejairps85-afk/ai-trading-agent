import unittest
import sqlite3
from decimal import Decimal
from tempfile import TemporaryDirectory
from pathlib import Path
from futures_lab.research_experience_store import ExperienceStore

class MemoryTests(unittest.TestCase):
    def test_persistence(self):
        with TemporaryDirectory() as tmp:
            path=Path(tmp)/"memory.db"
            s=ExperienceStore(path)
            args=dict(id="a",symbol="WINZ26",model="m1",decision_ns=10,features={"delta":2},direction=1)
            s.record(**args)
            with self.assertRaises(sqlite3.IntegrityError): s.record(**args)
            with self.assertRaises(ValueError): s.resolve(id="a",observed_ns=10,net=Decimal("-2"))
            s.resolve(id="a",observed_ns=20,net=Decimal("-2"))
            s.close()
            s=ExperienceStore(path)
            self.assertEqual(s.resolved_before(20),())
            self.assertEqual(s.resolved_before(21)[0]["net"],Decimal("-2"))
            with self.assertRaises(sqlite3.IntegrityError): s.resolve(id="a",observed_ns=22,net=Decimal("3"))
            s.close()
