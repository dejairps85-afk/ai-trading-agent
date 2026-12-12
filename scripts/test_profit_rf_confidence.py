import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from profit_rf_pilot import START, examples as original_examples
from test_profit_rf_multiday_integration import artificial_manifest
import profit_rf_confidence as q


class ConfidenceTests(unittest.TestCase):
    def test_future_and_gap(self):
        k=START+30
        bins={k:[20,5,0,0],k-10:[10,2,0,0],k-30:[10,0,0,0]}
        a=q.history(bins,k,1)
        self.assertEqual(a[-1],2)
        bins[k+10]=[999999,0,0,0]
        self.assertEqual(a,q.history(bins,k,1))
        self.assertEqual(a[5],0)

    def test_selective(self):
        r=q.selective([1,0,1,0],[.75,.65,.59,.1])
        self.assertEqual(r['0.6']['accepted'],2)
        self.assertEqual(r['0.75']['hit_rate'],1)
        self.assertEqual(r['0.7']['coverage'],.25)
        self.assertIsNone(q.selective([0],[.1])['0.6']['hit_rate'])
        with self.assertRaises(ValueError): q.selective([1],[float('nan')])

    def test_original_cohort_and_features(self):
        k=START+30
        m={k:[20,5,2,1]}; f={k:[2,10,1,5]}; p={k+11:[10,1],k+21:[11,1]}
        a,c=original_examples(f,m,p); b,d=q.examples(f,m,p)
        self.assertEqual(a,[(x,y,label) for x,y,_,_,label in b]); self.assertEqual(c,d)
        before=b[0][2:4]; p[k+21]=[9,1]
        after=q.examples(f,m,p)[0][0]
        self.assertEqual(before,after[2:4]); self.assertNotEqual(b[0][-1],after[-1])

    def test_integration(self):
        with TemporaryDirectory() as tmp:
            r=q.run(artificial_manifest(Path(tmp)))
            self.assertFalse(r['promotion_approved'])
            for asset,n in [('WIN',4),('WDO',17)]:
                rows=r['results'][asset]['daily']; self.assertEqual(len(rows),n)
                for row in rows:
                    self.assertTrue(all(d<row['day'] for d in row['training_dates']))
                    e=row['evaluation']; self.assertEqual(e['status'],'trained')
                    for name in ('mini_original','paired_original','mini_extended','paired_extended'):
                        counts=[e[name]['selective'][str(c)]['accepted'] for c in q.CUTS]
                        self.assertEqual(counts,sorted(counts,reverse=True))


if __name__=='__main__': unittest.main()
