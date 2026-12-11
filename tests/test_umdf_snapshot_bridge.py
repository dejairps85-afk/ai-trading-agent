import unittest
from futures_lab.umdf_snapshot_bridge import replay_recovery
from futures_lab.umdf_order_book import Order, DeleteOrder

class SnapshotBridgeTest(unittest.TestCase):
    def test_channel_replay(self):
        snapshots = {1: [Order(1,"buy",100,5), Order(2,"sell",101,8)]}
        packets = [(11,{}),(12,{1:[("change",Order(1,"buy",100,9))]}),
                   (13,{1:[("delete",DeleteOrder(2,"sell"))]})]
        rows = list(replay_recovery(10,snapshots,packets))
        self.assertEqual(rows[1]["levels"][1], (((100,9),),((101,8),)))
        self.assertEqual(rows[2]["levels"][1][1], ())
        self.assertFalse(rows[1]["training_approved"])

    def test_gap(self):
        with self.assertRaisesRegex(ValueError,"discontinuity"):
            list(replay_recovery(10,{1:[]},[(12,{})]))

    def test_wrap(self):
        self.assertEqual(next(replay_recovery(2**32-1,{1:[]},[(0,{})]))["sequence"],0)
