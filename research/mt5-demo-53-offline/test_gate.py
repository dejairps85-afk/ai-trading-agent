import tempfile, unittest
from dataclasses import replace
from pathlib import Path
from gate import *

C = Context(True, True, True, 100, 99, 0, 0, -1500, 2500, True, True)
S = Signal("fake-1", DIRECTIONAL_MODEL, DIRECTIONAL_TARGET, 1, .53, 99, 106, True)
class Gates(unittest.TestCase):
    def test_both_directions_and_duplicate(self):
        with tempfile.TemporaryDirectory() as t:
            p = Path(t) / 'demo.sqlite'
            fake = FakeExecutor()
            self.assertEqual(dispatch_offline(p,C,S,fake),'simulated')
            self.assertEqual(dispatch_offline(p,C,S,fake),'duplicate_or_uncertain')
            self.assertEqual(dispatch_offline(p,C,replace(S,key='fake-2',side=-1),fake),'simulated')
            self.assertEqual(fake.sent,[{'side':'buy','contracts':1},{'side':'sell','contracts':1}])
    def test_wrong_executor(self):
        with self.assertRaises(TypeError):
            dispatch_offline(':memory:',C,S,object())
    def test_account(self): self.assertEqual(reject(replace(C,account_verified_demo=False),S),"not_verified_demo")
    def test_clock(self): self.assertEqual(reject(replace(C,independent_clock_validated=False),S),"unverified_clock")
    def test_flat(self): self.assertEqual(reject(replace(C,pending_orders=1),S),"not_flat")
    def test_reconcile(self): self.assertEqual(reject(replace(C,broker_state_reconciled=False),S),"state_unknown")
    def test_protection(self): self.assertEqual(reject(replace(C,protection_verified=False),S),"protection_unverified")
    def test_risk(self): self.assertEqual(reject(replace(C,daily_net_centavos=-22501),S),"daily_loss_budget")
    def test_stale(self): self.assertEqual(reject(C,replace(S,deadline_utc=100)),"stale_signal")
    def test_stale_quote(self): self.assertEqual(reject(replace(C,bid_ask_utc=97),S),"stale_quote")
    def test_observable(self): self.assertEqual(reject(C,replace(S,model='observable',probability=.9)),"no_pinned_direction")
    def test_reference(self): self.assertEqual(reject(C,S,REFERENCE_CUT),"below_cut_or_invalid_probability")
    def test_low(self): self.assertEqual(reject(C,replace(S,probability=.5299)),"below_cut_or_invalid_probability")
    def test_causal(self): self.assertEqual(reject(C,replace(S,causal_integrity=False)),"unverified_signal_chain")
if __name__ == '__main__': unittest.main()
