import unittest
from futures_lab.research_labels import label_windows

class LabelTests(unittest.TestCase):
    def row(self,start,price,sid=1):
        return dict(symbol="WINZ26",security_id=sid,start_ns=start,end_ns=start+10,end_ticks=price)
    def labels(self,rows):
        return label_windows(rows,horizon=1,threshold_ticks=2)
    def test_forward(self):
        r=self.labels([self.row(0,100),self.row(10,103),self.row(20,102)])
        self.assertEqual([x["target_direction"] for x in r],[1,0])
        self.assertEqual(r[0]["label_end_ns"],20)
        self.assertFalse(r[0]["training_approved"])
    def test_gap(self):
        self.assertEqual(self.labels([self.row(0,100),self.row(20,103)]),())
    def test_isolation(self):
        self.assertEqual(self.labels([self.row(0,100),self.row(10,103,2)]),())
    def test_overlap(self):
        with self.assertRaises(ValueError):
            self.labels([self.row(0,100),self.row(5,103)])
