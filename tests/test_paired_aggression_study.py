import unittest
from datetime import datetime,timedelta,timezone
from futures_lab.session_observer import TradeEvent
from futures_lab.paired_aggression_study import PairedAggressionStudy
class PairTests(unittest.TestCase):
    def study(self):
        return PairedAggressionStudy(full_symbol="INDZ26",mini_symbol="WINZ26",session_date="2026-12-11")
    def e(self,s,i,t,p,q,side):
        return TradeEvent(s,str(i),datetime(2026,12,11,12,15,t,tzinfo=timezone.utc),p,q,side)
    def test_paired_window(self):
        st=self.study()
        for s,qty in (("INDZ26",50),("WINZ26",250)):
            st.add(self.e(s,1,1,100,qty,"buy"))
            if s=="WINZ26":
                st.add(self.e(s,2,6,101,1,"unknown"))
                st.add(self.e(s,3,11,104,1,"unknown"))
            st.add(self.e(s,4,12,104,1,"unknown"))
        r=st.finish()
        self.assertTrue(r["structurally_valid"])
        self.assertEqual(r["groups"],[dict(full_flow="buy",mini_flow="buy",outcomes={"up":1})])
        self.assertFalse(r["order_permission"])
    def test_unknown_and_ties(self):
        st=self.study()
        for e in [self.e("INDZ26",1,1,100,50,"buy"),self.e("INDZ26",2,1,102,1,"unknown"),self.e("INDZ26",3,12,100,1,"unknown"),self.e("WINZ26",1,1,100,250,"sell"),self.e("WINZ26",2,6,100,1,"buy"),self.e("WINZ26",3,6,103,1,"sell"),self.e("WINZ26",4,11,102,1,"unknown"),self.e("WINZ26",5,12,102,1,"unknown")]:st.add(e)
        self.assertEqual(st.finish()["groups"],[dict(full_flow="uncertain",mini_flow="sell",outcomes={"uncertain":1})])
    def test_duplicate_latches(self):
        st=self.study();e=self.e("INDZ26",1,1,100,50,"buy");st.add(e)
        with self.assertRaises(ValueError):st.add(e)
        self.assertFalse(st.finish()["structurally_valid"])
    def test_maturity(self):
        with self.assertRaises(ValueError):PairedAggressionStudy(full_symbol="DOLF27",mini_symbol="WDOZ26",session_date="2026-12-11")
    def test_missing_stream(self):
        st=self.study();st.add(self.e("INDZ26",1,1,100,50,"buy"))
        self.assertFalse(st.finish()["structurally_valid"])
    def test_terminal_excluded(self):
        st=self.study()
        for s in ("INDZ26","WINZ26"):st.add(self.e(s,1,1,100,50,"buy"));st.add(self.e(s,2,11,100,50,"buy"))
        self.assertEqual(st.finish()["counts"],{})
if __name__=="__main__":unittest.main()
