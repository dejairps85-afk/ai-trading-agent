import unittest
from datetime import date
from decimal import Decimal
from fractions import Fraction
from futures_lab.b3_term_structure import settlement_curve

class CurveTests(unittest.TestCase):
    def test_order_and_spread(self):
        a=dict(report_date=date(2023,6,12),symbol="WDON23",security_id=1,expiry=date(2023,7,3),settlement=Decimal("4886.029"))
        b=dict(a,symbol="WDOQ23",security_id=2,expiry=date(2023,8,1),settlement=Decimal("4910.565"))
        r=settlement_curve([b,a],family="WDO")
        self.assertEqual(r["points"][0]["symbol"],"WDON23")
        self.assertEqual(r["points"][1]["relative_to_front"],Fraction(24536,4886029))
        self.assertFalse(r["forecast"])
        self.assertFalse(r["training_approved"])
        for rows in ([a,a],[a,dict(b,report_date=date(2023,6,13))],[a,dict(b,symbol="WINQ23")]):
            with self.assertRaises(ValueError):
                settlement_curve(rows,family="WDO")
