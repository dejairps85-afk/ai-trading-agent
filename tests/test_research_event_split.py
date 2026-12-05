import unittest
from futures_lab.research_event_split import split_events

class EventSplitTests(unittest.TestCase):
    def test_purge(self):
        rows=[dict(start=i*100,end=(i+1)*100,label_end=(i+2)*100) for i in range(234)]
        r=split_events(rows)
        self.assertEqual((len(r["train"]),r["purged"],len(r["validation"])),(162,1,71))
        self.assertLessEqual(max(x["label_end"] for x in r["train"]),r["validation"][0]["start"])
        self.assertFalse(r["performance_evidence"])
    def test_reverse_rejected(self):
        rows=[dict(start=i,end=i+1,label_end=i+2) for i in (2,1,0)]
        with self.assertRaises(ValueError):
            split_events(rows)
