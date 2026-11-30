import unittest
from tempfile import TemporaryDirectory
from decimal import Decimal
from futures_lab.research_q_agent import QAgent
from futures_lab.research_q_checkpoint import save_checkpoint,load_checkpoint

class CheckpointTests(unittest.TestCase):
    def test_restore(self):
        a=QAgent()
        a.update((1,),1,Decimal(10),(2,),terminal=True)
        with TemporaryDirectory() as d:
            p=save_checkpoint(a,d,symbol="WINZ26",trained_until_ns=10,state_schema="v1")
            def load(before):
                return load_checkpoint(p,symbol="WINZ26",state_schema="v1",before_ns=before)
            b=load(11)
            self.assertEqual(a.values((1,)),b.values((1,)))
            b.update((1,),1,Decimal(10),(2,),terminal=True)
            self.assertGreater(b.values((1,))[2],a.values((1,))[2])
            with self.assertRaises(ValueError):
                load(10)
            p.write_bytes(b"{}")
            with self.assertRaises(ValueError):
                load(11)
