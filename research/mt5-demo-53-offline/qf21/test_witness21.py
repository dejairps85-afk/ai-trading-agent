import json
import tempfile
import unittest
from pathlib import Path

from evidence21 import DAY, MINI, START
from witness21 import StoreProvider, publish, stable_interval


class Api:
    COPY_TICKS_ALL = 0
    def __init__(self):
        self.rows = [dict(time=1, time_msc=1000, bid=5., ask=5.5,
                          last=5.25, volume=3, flags=56, volume_real=3.)]
        self.bad = False
    def copy_ticks_range(self, *args):
        if self.bad:
            self.bad = False
            return []
        return list(self.rows)
    def last_error(self):
        return (1, "Success")


class Tests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.secret = b"x" * 32
        self.end = int(START // 10 + 1) * 10 * 1000

    def make(self):
        return stable_interval(Api(), MINI, self.end-10000, self.end,
            receipt_msc=self.end+50, segment=1, first_seq=0,
            secret=self.secret)

    def test_signed_roundtrip(self):
        payload = self.make()
        publish(self.root/DAY/MINI/(str(self.end)+".json"), payload)
        row = StoreProvider(self.root, self.secret)(MINI,self.end-10000,self.end)
        self.assertEqual(row.symbol, MINI)
        self.assertEqual(row.first_seq, 0)
        self.assertEqual(row.last_seq, 0)
        self.assertEqual(len(row.trades), 1)

    def test_tamper_fails(self):
        payload = self.make()
        path = self.root/DAY/MINI/(str(self.end)+".json")
        publish(path, payload)
        changed = json.loads(path.read_text())
        changed["received"] += 1
        path.write_text(json.dumps(changed))
        with self.assertRaisesRegex(ValueError, "signature"):
            StoreProvider(self.root,self.secret)(MINI,self.end-10000,self.end)

    def test_unstable_range_fails(self):
        api=Api(); api.bad=True
        with self.assertRaisesRegex(ValueError,"unstable"):
            stable_interval(api,MINI,self.end-10000,self.end,
                receipt_msc=self.end+50,segment=1,first_seq=0,
                secret=self.secret,max_reads=2)

    def test_wdo_25_vs_23_is_explicit_veto(self):
        api=Api()
        api.rows=[dict(time=i,time_msc=i*1000,bid=5.,ask=5.5,last=5.25,
            volume=3,flags=56,volume_real=3.) for i in range(25)]
        calls=[0]
        original=api.copy_ticks_range
        def divergent(*args):
            calls[0]+=1
            rows=original(*args)
            return rows if calls[0]==1 else rows[:23]
        api.copy_ticks_range=divergent
        with self.assertRaisesRegex(ValueError,"witness_range_unstable"):
            stable_interval(api,MINI,self.end-10000,self.end,
                receipt_msc=self.end+50,segment=1,first_seq=0,
                secret=self.secret,max_reads=2)

    def test_third_read_may_confirm_settled_second_read(self):
        api=Api()
        settled=list(api.rows)
        calls=[0]
        def settling(*args):
            calls[0]+=1
            return [] if calls[0] == 1 else list(settled)
        api.copy_ticks_range=settling
        payload=stable_interval(api,MINI,self.end-10000,self.end,
            receipt_msc=self.end+50,segment=1,first_seq=0,
            secret=self.secret,max_reads=3)
        self.assertEqual(calls[0],3)
        self.assertEqual(len(payload["trades"]),1)

    def test_no_overwrite(self):
        payload=self.make(); path=self.root/DAY/MINI/(str(self.end)+".json")
        publish(path,payload)
        with self.assertRaises(FileExistsError): publish(path,payload)

    def test_empty_complete_interval_roundtrip(self):
        api=Api(); api.rows=[]
        payload=stable_interval(api,MINI,self.end-10000,self.end,
            receipt_msc=self.end+50,segment=1,first_seq=7,
            secret=self.secret)
        path=self.root/DAY/MINI/(str(self.end)+".json")
        publish(path,payload)
        row=StoreProvider(self.root,self.secret)(MINI,self.end-10000,self.end)
        self.assertEqual(row.first_seq,7)
        self.assertEqual(row.last_seq,6)
        self.assertEqual(row.trades,())


if __name__ == "__main__":
    unittest.main()
