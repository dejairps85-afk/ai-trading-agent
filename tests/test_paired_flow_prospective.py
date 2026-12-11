import unittest
from futures_lab.paired_flow_prospective import summarize,run

def report(day="2026-12-11",idx=1):
    return dict(session_date=day,mini_symbol="WINZ26",full_symbol="INDZ26",structurally_valid=True,observation_seconds=5,latency_seconds=1,horizon_seconds=5,grid_seconds=15,full_min=50,mini_min=250,archives=[dict(symbol=s,session_date=day,archive_digest=format(idx*2+i,"064x")) for i,s in enumerate(("INDZ26","WINZ26"))],groups=[dict(full_flow="buy",mini_flow="buy",outcomes={"up":1,"unobserved":1}),dict(full_flow="uncertain",mini_flow="buy",outcomes={"down":1})],counts={"scheduled":3,"outcome_up":1,"outcome_unobserved":1,"outcome_down":1})

class ProspectiveTests(unittest.TestCase):
    def test_missing_counted(self):
        r=summarize([report()]);b=r["results"]["WIN"]["buy"]
        self.assertEqual(b["equal_day_rate_difference"],.5)
        self.assertEqual(b["confirmed_n"],2)
        self.assertFalse(b["minimum_descriptive_sample_met"])
        self.assertFalse(r["training_approved"])
    def test_duplicate_date(self):
        with self.assertRaisesRegex(ValueError,"repeated session"):summarize([report(),report(idx=2)])
    def test_duplicate_hash(self):
        with self.assertRaisesRegex(ValueError,"archive digest"):summarize([report(),report("2026-12-14")])
    def test_equal_session_weights(self):
        a=report();b=report("2026-12-14",2)
        b["groups"][0]["outcomes"]={"down":100}
        b["counts"]={"scheduled":101,"outcome_down":101}
        self.assertEqual(summarize([a,b])["results"]["WIN"]["buy"]["equal_day_rate_difference"],.25)
    def test_counts(self):
        r=report();r["counts"]["scheduled"]=4
        with self.assertRaisesRegex(ValueError,"accounting"):summarize([r])
    def test_protocol(self):
        r=report();r["full_min"]=25
        with self.assertRaisesRegex(ValueError,"protocol"):summarize([r])
    def test_holdout_before_access(self):
        with self.assertRaisesRegex(ValueError,"Prospective"):run([dict(symbol="WINZ26",session_date="2026-12-04",path="missing.sqlite")])
    def test_empty(self):
        self.assertIsNone(run([])["results"]["WIN"]["buy"]["equal_day_rate_difference"])
if __name__=="__main__":unittest.main()
