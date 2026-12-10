import unittest
from futures_lab.sbe_phase_gate import PhaseGate
from futures_lab.umdf_order_book import Order


class PhaseGateTests(unittest.TestCase):
    def gate(self,verified=True):
        return PhaseGate(security_id=123,continuous_statuses={"CONTINUOUS"},status_mapping_verified=verified,depth=1)

    def observe(self,g,seq,status="CONTINUOUS",qty=10,reset=False,version=1):
        return g.observe(sequence=seq,version=version,security_id=123,status=status,
                         orders=[Order(1,"buy",100,qty),Order(2,"sell",101,10)],reset=reset)

    def test_open_then_continuous(self):
        g=self.gate()
        self.assertFalse(self.observe(g,1)["accepted"])
        out=self.observe(g,2,qty=15)
        self.assertTrue(out["accepted"])
        self.assertEqual(out["packet_ofi_proxy"],(5,))
        self.assertFalse(out["training_approved"])

    def test_auction_and_reset_break_history(self):
        g=self.gate()
        for seq,status,reset in [(1,"CONTINUOUS",False),(2,"AUCTION",False),(3,"CONTINUOUS",False),(4,"CONTINUOUS",True),(5,"CONTINUOUS",False)]:
            self.assertFalse(self.observe(g,seq,status,reset=reset)["accepted"])
        self.assertTrue(self.observe(g,6)["accepted"])

    def test_sequence_and_version(self):
        g=self.gate()
        self.observe(g,1)
        self.assertFalse(self.observe(g,3)["accepted"])
        self.assertFalse(self.observe(g,4,version=2)["accepted"])

    def test_unknown_mapping_blocked(self):
        g=self.gate(False)
        self.observe(g,1)
        self.assertFalse(self.observe(g,2)["accepted"])
