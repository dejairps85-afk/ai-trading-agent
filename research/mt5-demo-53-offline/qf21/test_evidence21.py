import unittest
from dataclasses import replace
from types import SimpleNamespace
from evidence21 import (DAY, MINI, FULL, START, CLOCK_SHIFT, Evidence, Interval,
                        GlobalHealth, Mt5ShadowRunner)


class Tests(unittest.TestCase):
    def setUp(self):
        self.r=SimpleNamespace(connection_segment=1,session_date=DAY,
            shift_seconds=CLOCK_SHIFT,mini=MINI,full=FULL,buffers={},watermarks_msc={})
        self.d={}
        self.e=Evidence(self.r,lambda s,l,h:self.d[s],GlobalHealth,"test")
        self.t=int(START*1000)
        self.step()
        self.step()

    def step(self,change=None):
        self.t+=10000
        t=self.t-CLOCK_SHIFT*1000
        seq=self.t//10000
        for s in (MINI,FULL):
            row=dict(time=t//1000-1,time_msc=t-1,flags=56,volume=3,volume_real=3.,
                     bid=5.,ask=5.5,last=5.)
            self.r.buffers[s]=[row]
            self.r.watermarks_msc[s]=t
            self.d[s]=Interval(DAY,s,self.t-10000,self.t,self.t+20,1,seq,seq,
                               ((seq,Mt5ShadowRunner._key(row)),))
        if change:
            change()
        return self.e(self.t,self.t+100).proofs

    def test_complete(self):
        self.assertEqual(set(self.step()),{MINI,FULL})
        self.assertEqual(self.r.funnel["coverage"]["ready"],1)

    def test_mismatch(self):
        self.assertFalse(self.step(lambda:self.r.buffers[FULL][0].update(volume=4)))
        self.assertFalse(self.step())

    def test_gap(self):
        self.assertFalse(self.step(lambda:self.d.update({FULL:replace(self.d[FULL],last_seq=2)})))

    def test_late(self):
        self.assertFalse(self.step(lambda:self.d.update({FULL:replace(self.d[FULL],received=self.t+101)})))

    def test_disconnect(self):
        self.r.connection_segment=2
        self.assertFalse(self.step())

    def test_missing(self):
        self.assertFalse(self.step(lambda:self.d.pop(MINI)))

    def test_duplicate(self):
        self.assertFalse(self.step(lambda:self.r.buffers[MINI].append(self.r.buffers[MINI][0])))

    def test_equal_multiset_with_different_order_is_valid(self):
        def reordered_duplicates():
            for s in (MINI,FULL):
                first=self.r.buffers[s][0]
                second=dict(first,time_msc=first["time_msc"]-1)
                second["time"]=second["time_msc"]//1000
                self.r.buffers[s]=[first,second,first]
                a=self.d[s]
                keys=(Mt5ShadowRunner._key(second),
                      Mt5ShadowRunner._key(first),
                      Mt5ShadowRunner._key(first))
                self.d[s]=replace(a,last_seq=a.first_seq+2,
                                  trades=tuple((a.first_seq+i,key)
                                               for i,key in enumerate(keys)))
        self.assertEqual(set(self.step(reordered_duplicates)),{MINI,FULL})

    def test_mismatch_diagnostic_names_symbol_and_cardinality(self):
        self.step(lambda:self.r.buffers[FULL][0].update(volume=4))
        reasons=self.r.funnel["coverage"]["blocked_by_reason"]
        self.assertEqual({"buffer_mismatch": 1}, reasons)

    def test_dynamic_mismatches_use_one_metric_category(self):
        for volume in range(4, 104):
            self.step(lambda v=volume:
                      self.r.buffers[FULL][0].update(volume=v))
        reasons=self.r.funnel["coverage"]["blocked_by_reason"]
        self.assertEqual(["buffer_mismatch"], list(reasons))
        self.assertEqual(100, reasons["buffer_mismatch"])

    def test_complete_empty_interval_is_valid_after_warmup(self):
        def empty():
            for s in (MINI,FULL):
                a=self.d[s]
                self.r.buffers[s]=[]
                self.d[s]=replace(a,last_seq=a.first_seq-1,trades=())
        self.assertEqual(set(self.step(empty)),{MINI,FULL})

    def test_proof_receipt_not_next_trade_closes_empty_interval(self):
        def empty_with_lagging_trade_watermark():
            for s in (MINI,FULL):
                a=self.d[s]
                self.r.buffers[s]=[]
                self.r.watermarks_msc[s]=a.start-CLOCK_SHIFT*1000
                self.d[s]=replace(a,last_seq=a.first_seq-1,trades=())
        proof=self.step(empty_with_lagging_trade_watermark)
        self.assertEqual(set(proof),{MINI,FULL})
