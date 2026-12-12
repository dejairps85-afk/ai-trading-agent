import unittest
from datetime import date,timedelta
from decimal import Decimal
from futures_lab.profit_flow_protocol import freeze_flow_protocol
from futures_lab.profit_flow_evidence import screen_synthetic_flow_evidence


class FlowEvidenceTests(unittest.TestCase):
    dates=tuple(date(2027,1,1)+timedelta(days=i) for i in range(30))
    protocol=freeze_flow_protocol(inspected_through=date(2026,12,11),sessions=dates)

    def report(self,d,pair,delta=2,n=10,missing=0):
        full,mini=pair.split('/')
        expiry='G27' if d.day>15 else 'F27'
        def group(v):
            return {'candidates':n+missing,'observed':n,'missing':missing,
                    'mean_signed_ticks':Decimal(v) if n else None}
        a,b=group(delta),group(0)
        all_group={'candidates':2*(n+missing),'observed':2*n,'missing':2*missing,
                   'mean_signed_ticks':Decimal(delta)/2 if n else None}
        return {'synthetic':True,'session_date':d,'symbol':mini+expiry,
                'full_symbol':full+expiry,'seconds':10,'latency_seconds':1,
                'mini_threshold':Decimal('.20'),'horizons':(5,10,30,60),
                'training_approved':False,'promotion_approved':False,
                'order_permission':False,'execution_pnl_available':False,
                'summary':{10:{'mini_only':all_group,'full_confirmed':a,'not_confirmed':b}}}

    def inventory(self):
        return {p:{d:self.report(d,p) for d in self.dates} for p in ('IND/WIN','DOL/WDO')}

    def screen(self,r=None):
        return screen_synthetic_flow_evidence(self.protocol,self.inventory() if r is None else r,synthetic=True)

    def test_all_positive_with_two_pair_correction(self):
        r=self.screen()
        a=r['pairs']['IND/WIN']
        self.assertEqual(a['conditional_adjusted_p'],Decimal('0.03125'))
        self.assertEqual(a['mean_difference_ticks'],2)
        self.assertTrue(a['numerical_screen_pass'])
        self.assertFalse(r['training_approved'])
        self.assertFalse(r['independence_verified'])

    def test_missing_day_does_not_compact_blocks(self):
        x=self.inventory(); del x['IND/WIN'][self.dates[1]]
        a=self.screen(x)['pairs']['IND/WIN']
        self.assertEqual(a['block_means_ticks'],[None,2,2,2,2,2])
        self.assertFalse(a['numerical_screen_pass'])
        self.assertEqual(a['observed_sessions'],29)

    def test_low_coverage_and_low_count(self):
        for n,m in ((10,3),(9,0),(0,0)):
            x=self.inventory(); d=self.dates[0]
            x['IND/WIN'][d]=self.report(d,'IND/WIN',n=n,missing=m)
            self.assertEqual(self.screen(x)['pairs']['IND/WIN']['daily'][0]['reason'],
                             'insufficient_group_coverage')

    def test_negative_block_prevents_pass(self):
        x=self.inventory()
        for d in self.dates[:5]: x['IND/WIN'][d]=self.report(d,'IND/WIN',delta=-2)
        a=self.screen(x)['pairs']['IND/WIN']
        self.assertEqual(a['conditional_adjusted_p'],Decimal('0.21875'))
        self.assertFalse(a['numerical_screen_pass'])

    def test_missing_pair_retains_family_size(self):
        x=self.inventory(); x['DOL/WDO']={}
        r=self.screen(x)
        self.assertEqual(r['family_size'],2)
        self.assertFalse(r['pairs']['DOL/WDO']['numerical_screen_pass'])
        self.assertEqual(r['pairs']['IND/WIN']['conditional_adjusted_p'],Decimal('.03125'))

    def test_changed_clock_unregistered_and_mixed_expiry_rejected(self):
        for key,value in (('latency_seconds',2),('full_symbol','INDX26')):
            x=self.inventory(); x['IND/WIN'][self.dates[0]][key]=value
            with self.assertRaises(ValueError): self.screen(x)
        x=self.inventory(); x['IND/WIN'][date(2026,12,10)]={}
        with self.assertRaises(ValueError): self.screen(x)

    def test_real_and_inconsistent_counts_rejected(self):
        with self.assertRaises(ValueError):
            screen_synthetic_flow_evidence(self.protocol,self.inventory(),synthetic=False)
        x=self.inventory(); x['IND/WIN'][self.dates[0]]['summary'][10]['mini_only']['observed']-=1
        with self.assertRaises(ValueError): self.screen(x)


if __name__=='__main__':
    unittest.main()
