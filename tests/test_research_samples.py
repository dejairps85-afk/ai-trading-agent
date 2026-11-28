import unittest
from futures_lab.research_samples import prepare_samples,to_sample,FEATURES

class SampleTests(unittest.TestCase):
    def row(self,i):
        return dict(symbol="WINZ26",security_id=1,start_ns=i*10,end_ns=(i+1)*10,end_ticks=100+i,buy=3,sell=1,unknown=0,delta=2,coverage=[1,1],spread_ticks=1,imbalance=[1,2],microprice_ticks=[201,2],future_secret=999)
    def test_split(self):
        result=prepare_samples([self.row(i) for i in range(12)],horizon=1,threshold_ticks=1,validation_start=40,test_start=80)
        self.assertEqual([len(result[k]) for k in ("train","validation","test")],[3,3,3])
        self.assertLessEqual(result["train"][-1].label_end_ns,40)
        self.assertEqual(len(result["test"][0].inputs),len(FEATURES))
        self.assertNotIn(999,result["test"][0].inputs)
    def test_invalid_ratio(self):
        row=dict(self.row(0),label_end_ns=20,target_direction=1,coverage=[1,0])
        with self.assertRaises(ValueError):
            to_sample(row)
