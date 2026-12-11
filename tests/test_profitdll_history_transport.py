import unittest
from futures_lab.profitdll_history_transport import HistoryTransport
from futures_lab.profitdll_history_consumer import HistoricalRequest
class Fake:
    def __init__(self,mode="ok"):self.mode=mode;self.closed=False
    def initialize(self,sink,*credentials):
        self.sink=sink
        for k,v in ((0,0),(2,4),(3,0)):sink("state",k,v)
        return 0
    def register_history(self):return 0
    def request(self,s,e,a,b):
        if self.mode=="disconnect":self.sink("state",2,0)
        self.sink("trade",s,e,0,"11/12/2026 09:15:01.000",1,100.,50,2)
        if self.mode!="incomplete":self.sink("progress",s,e,0,100)
        return 0
    def finalize(self):
        self.closed=True
        if self.mode=="late":self.sink("trade","INDZ26","F",0,"11/12/2026 09:15:02.000",2,100.,50,2)
        self.sink("state",2,0)
        return 0
class TransportTests(unittest.TestCase):
    def collect(self,mode="ok",capacity=32):
        b=Fake(mode);t=HistoryTransport(b,capacity=capacity)
        r=HistoricalRequest("INDZ26","2026-12-11")
        out=t.collect(r,activation="synthetic",user="synthetic",password="synthetic",connect_timeout=.01,history_timeout=.01)
        self.assertTrue(b.closed)
        return out
    def test_immediate_callbacks(self):
        r=self.collect();self.assertTrue(r["structurally_valid"]);self.assertEqual(r["records"],1)
        self.assertFalse(r["order_permission"])
    def test_disconnect(self):
        self.assertFalse(self.collect("disconnect")["structurally_valid"])
    def test_late(self):
        self.assertFalse(self.collect("late")["structurally_valid"])
    def test_incomplete(self):
        self.assertFalse(self.collect("incomplete")["structurally_valid"])
    def test_overflow(self):
        self.assertFalse(self.collect(capacity=1)["structurally_valid"])
if __name__=="__main__":unittest.main()
