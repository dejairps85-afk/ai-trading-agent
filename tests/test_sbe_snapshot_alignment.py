import unittest
from futures_lab.sbe_snapshot import SnapshotHeader
from futures_lab.sbe_snapshot_alignment import plan_alignment


class SnapshotAlignmentTests(unittest.TestCase):
    def snapshot(self):
        return SnapshotHeader(123,100,17,2,3,4,900,10124)

    def plan(self, seqs):
        return plan_alignment(self.snapshot(),[(10124,s) for s in seqs],
                              channel_identity_verified=True)

    def test_consecutive_suffix(self):
        out=self.plan([98,99,100,101,102])
        self.assertTrue(out["alignment_candidate"])
        self.assertEqual(out["replay_indices"],(3,4))
        self.assertFalse(out["book_continuity_verified"])
        self.assertFalse(out["training_approved"])

    def test_no_anchor_overlap_required_if_first_next(self):
        self.assertTrue(self.plan([101,102])["alignment_candidate"])

    def test_gaps_duplicates_and_backward_fail(self):
        for seqs in ([102,103],[100,101,103],[100,101,101],[100,101,100],[99,100],[]):
            with self.subTest(seqs=seqs):
                out=self.plan(seqs)
                self.assertFalse(out["alignment_candidate"])
                self.assertEqual(out["replay_indices"],())

    def test_version_and_channel_must_match(self):
        for packets,verified in (([(10125,101)],True), ([(10124,101)],False)):
            out=plan_alignment(self.snapshot(),packets,channel_identity_verified=verified)
            self.assertFalse(out["alignment_candidate"])
            self.assertFalse(out["live_approved"])
