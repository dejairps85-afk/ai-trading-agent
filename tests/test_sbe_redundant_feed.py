import unittest
from futures_lab.sbe_redundant_feed import Packet,reconcile


class RedundantFeedTests(unittest.TestCase):
    def packets(self,seqs):
        return [Packet(50,10124,s,str(s).encode()) for s in seqs]

    def run_merge(self,a,b,verified=True):
        return reconcile(a,b,channel=50,version=10124,start=10,end=15,
                         feed_identity_verified=verified,min_overlap=2)

    def test_bracketed_repair(self):
        out=self.run_merge(self.packets([10,11,14,15]),self.packets(range(10,16)))
        self.assertTrue(out["replay_candidate"])
        self.assertEqual(out["recovered"],(12,13))
        self.assertEqual([p.sequence for p in out["packets"]],list(range(10,16)))
        self.assertFalse(out["training_approved"])

    def test_payload_conflict_blocks(self):
        b=self.packets(range(10,16))
        b[1]=Packet(50,10124,11,b"wrong")
        out=self.run_merge(self.packets([10,11,14,15]),b)
        self.assertIn("payload_conflict",out["reasons"])
        self.assertEqual(out["packets"],())

    def test_gap_and_unbracketed_repair(self):
        out=self.run_merge(self.packets([11,12,15]),self.packets([10,11,12,15]))
        self.assertIn("unrecovered_gap",out["reasons"])
        self.assertIn("unbracketed_repair",out["reasons"])

    def test_unverified_identity_blocks(self):
        self.assertFalse(self.run_merge(self.packets(range(10,16)),self.packets(range(10,16)),False)["replay_candidate"])

    def test_duplicate_and_out_of_order(self):
        a=self.packets([10,11,11,12,13,14,15])
        self.assertEqual(self.run_merge(a,self.packets(range(10,16)))["primary_duplicates"],1)
        with self.assertRaises(ValueError):
            self.run_merge(self.packets([10,12,11]),self.packets(range(10,16)))

    def test_conflicting_duplicate_blocks(self):
        a=self.packets([10,11])+[Packet(50,10124,11,b"conflict")]
        with self.assertRaises(ValueError):
            self.run_merge(a,self.packets(range(10,16)))
