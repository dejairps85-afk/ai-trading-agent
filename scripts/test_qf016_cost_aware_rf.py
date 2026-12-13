import unittest
from decimal import Decimal as D
from qf016_cost_aware_rf import examples, summarize

class CostAware(unittest.TestCase):
    def test_cost_and_nonoverlap(self):
        k=36000
        a={k:[80,20,0,0],k+10:[80,20,0,0]}
        p={k+11:[2000,1],k+21:[2010,1],k+31:[2020,1]}
        r,c=examples(a,a,p,"WIN",D(5))
        self.assertEqual(len(r),1)
        self.assertEqual(c["overlap"],1)
        self.assertAlmostEqual(r[0][2],7.49)

    def test_short_and_wdo_cost(self):
        k=36000
        a={k:[20,80,0,0]}
        r,c=examples(a,a,{k+11:[10000,1],k+21:[9996,1]},"WDO",D("0.5"))
        self.assertAlmostEqual(r[0][2],7.60)

    def test_missing(self):
        k=36000
        a={k:[80,20,0,0]}
        self.assertEqual(examples({},a,{},"WIN",D(5))[1]["missing_full"],1)
        self.assertEqual(examples(a,a,{},"WIN",D(5))[1]["missing_endpoint"],1)

    def test_missing_endpoint_does_not_release_reserved_window(self):
        k=36000
        a={k:[80,20,0,0],k+10:[80,20,0,0]}
        r,c=examples(a,a,{k+21:[2010,1],k+31:[2020,1]},"WIN",D(5))
        self.assertEqual(r,[])
        self.assertEqual(c["missing_endpoint"],1)
        self.assertEqual(c["overlap"],1)

    def test_metrics(self):
        s=summarize([3,-2,1],[True,True,False])
        self.assertEqual(s["net_markout_brl"],1)
        self.assertEqual(s["markout_drawdown_brl"],2)
        self.assertEqual(s["profit_factor_proxy"],1.5)
        self.assertEqual(summarize([3],[False])["net_markout_brl"],0)
        self.assertEqual(summarize([3],[True],1)["net_markout_brl"],2)

if __name__=="__main__":
    unittest.main()
