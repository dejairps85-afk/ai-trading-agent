import unittest
from futures_lab.sbe_absorption_windows import assess_window


class AbsorptionWindowTests(unittest.TestCase):
    def sample(self,**changes):
        x=dict(buy=10,sell=100,unknown=0,trade_quantity=110,
               start_mid_twice=200,end_mid_twice=199,min_mid_twice=198,max_mid_twice=202,
               bid_added=40,ask_added=1,bid_initial=20,ask_initial=10,
               bid_final=30,ask_final=10,valid=True)
        return assess_window(**dict(x,**changes))

    def test_buy_candidate(self):
        out=self.sample()
        self.assertEqual(out["hypothesis"],"possible_buy_absorption")
        self.assertEqual(out["delta"],-90)
        self.assertEqual(out["mid_displacement_ticks"],"-1/2")
        self.assertFalse(out["training_approved"])

    def test_sell_candidate(self):
        self.assertEqual(self.sample(buy=100,sell=10,ask_added=40)["hypothesis"],"possible_sell_absorption")

    def test_volume_mismatch_or_unknown_blocks(self):
        for changes in (dict(trade_quantity=109),dict(unknown=1,trade_quantity=111),dict(valid=False)):
            self.assertEqual(self.sample(**changes)["hypothesis"],"insufficient_evidence")

    def test_no_replenishment_or_adverse_excursion(self):
        for changes in (dict(bid_added=0),dict(min_mid_twice=190),dict(bid_final=19)):
            self.assertEqual(self.sample(**changes)["hypothesis"],"none")
